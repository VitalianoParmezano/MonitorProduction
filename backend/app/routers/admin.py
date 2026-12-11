"""Адмін-ендпоінти (HTTP Basic): партії, моделі, норми, техпроцеси, база даних."""
import datetime
import decimal
import os
import secrets
import uuid

import psycopg
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from psycopg import errors as pgerrors

from .. import config, db, results
from .public import (
    BATCH_PROGRESS_SELECT,
    _batch_summary,
    _card,
    _datasheet_url,
    _num,
    _process_list,
)

security = HTTPBasic()


def require_auth(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    ok_user = secrets.compare_digest(credentials.username.encode("utf-8"), config.ADMIN_USER.encode("utf-8"))
    ok_pass = secrets.compare_digest(credentials.password.encode("utf-8"), config.ADMIN_PASSWORD.encode("utf-8"))
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=401,
            detail="Невірний логін або пароль",
            headers={"WWW-Authenticate": 'Basic realm="admin"'},
        )
    return credentials.username


router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_auth)])


# --- Допоміжні функції ---

def _jsonable(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v


def _is_pdf(content: bytes) -> bool:
    return content[:5] == b"%PDF-"


def _instruction_url(pdf_path) -> str | None:
    """Публічне посилання на PDF-інструкцію (файли роздає Nginx із uploads/)."""
    return f"/uploads/instructions/{pdf_path}" if pdf_path else None


def _save_limits(conn, id_product: int, limits: list) -> None:
    for l in limits:
        cid = l["id_characteristic"]
        mn = l.get("min_value")
        mx = l.get("max_value")
        if mn is not None and mn < 0:
            raise HTTPException(status_code=422, detail="Мінімум не може бути від'ємним")
        if mx is not None and mx < 0:
            raise HTTPException(status_code=422, detail="Максимум не може бути від'ємним")
        if mn is not None and mx is not None and mn > mx:
            raise HTTPException(status_code=422, detail="Мінімум не може бути більшим за максимум")

        char = conn.execute(
            "SELECT unit FROM tech_characteristics WHERE id = %s", (cid,)
        ).fetchone()
        if char is None:
            raise HTTPException(status_code=422, detail="Характеристику не знайдено")
        if char["unit"] is None:
            raise HTTPException(status_code=422, detail="Норма задається лише для числових характеристик")

        if mn is None and mx is None:
            conn.execute(
                "DELETE FROM product_limits WHERE id_product = %s AND id_characteristic = %s",
                (id_product, cid),
            )
        else:
            conn.execute(
                """
                INSERT INTO product_limits (id_product, id_characteristic, min_value, max_value)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (id_product, id_characteristic)
                DO UPDATE SET min_value = EXCLUDED.min_value, max_value = EXCLUDED.max_value
                """,
                (id_product, cid, mn, mx),
            )


def _product_dict(product_id: int) -> dict:
    row = db.fetch_one("SELECT id, name, datasheet_path FROM products WHERE id = %s", (product_id,))
    if row is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")
    limits = db.fetch_all(
        "SELECT id_characteristic, min_value, max_value FROM product_limits "
        "WHERE id_product = %s ORDER BY id_characteristic",
        (product_id,),
    )
    return {
        "id": row["id"],
        "name": row["name"],
        "datasheet_url": _datasheet_url(row["datasheet_path"]),
        "limits": [
            {
                "id_characteristic": l["id_characteristic"],
                "min_value": _num(l["min_value"]),
                "max_value": _num(l["max_value"]),
            }
            for l in limits
        ],
    }


# --- Тіла запитів ---

class LimitBody(BaseModel):
    id_characteristic: int
    min_value: float | None = None
    max_value: float | None = None


class ProductCreateBody(BaseModel):
    name: str
    limits: list[LimitBody] = []


class ProductUpdateBody(BaseModel):
    name: str | None = None
    limits: list[LimitBody] | None = None


class ProcessBody(BaseModel):
    operations: list[int]


class BatchCreateBody(BaseModel):
    name: str
    id_product: int
    planned_qty: int
    notes: str | None = None


class BatchPatchBody(BaseModel):
    name: str | None = None
    planned_qty: int | None = None
    notes: str | None = None


class UnitPatchBody(BaseModel):
    barcode: str | None = None
    notes: str | None = None


class DriverBody(BaseModel):
    value_text: str


class QueryBuilderBody(BaseModel):
    id_product: int | None = None
    id_batch: int | None = None
    id_characteristic: int | None = None
    condition: str
    id_tech_operation: int | None = None
    value: float | None = None


class SqlBody(BaseModel):
    sql: str


# --- Моделі ---

@router.get("/products")
def products_list():
    rows = db.fetch_all("SELECT id FROM products ORDER BY id")
    return [_product_dict(r["id"]) for r in rows]


@router.post("/products", status_code=201)
def products_create(body: ProductCreateBody):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Назва не може бути порожньою")
    with db.get_pool().connection() as conn:
        with conn.transaction():
            created = conn.execute(
                "INSERT INTO products (name) VALUES (%s) RETURNING id", (name,)
            ).fetchone()
            _save_limits(conn, created["id"], [l.model_dump() for l in body.limits])
    return _product_dict(created["id"])


@router.put("/products/{product_id}")
def products_update(product_id: int, body: ProductUpdateBody):
    if db.fetch_one("SELECT id FROM products WHERE id = %s", (product_id,)) is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")
    with db.get_pool().connection() as conn:
        with conn.transaction():
            if body.name is not None:
                name = body.name.strip()
                if not name:
                    raise HTTPException(status_code=422, detail="Назва не може бути порожньою")
                conn.execute("UPDATE products SET name = %s WHERE id = %s", (name, product_id))
            if body.limits is not None:
                _save_limits(conn, product_id, [l.model_dump() for l in body.limits])
    return _product_dict(product_id)


@router.delete("/products/{product_id}")
def products_delete(product_id: int):
    if db.fetch_one("SELECT id FROM products WHERE id = %s", (product_id,)) is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")
    refs = db.fetch_one("SELECT count(*) AS n FROM batches WHERE id_product = %s", (product_id,))
    if refs["n"] > 0:
        raise HTTPException(status_code=409, detail="Модель має партії; видалення неможливе")
    # Файли інструкцій каскад із БД не прибирає: шляхи читаємо до DELETE.
    instructions = db.fetch_all(
        "SELECT pdf_path FROM tech_operation_instruction WHERE id_product = %s",
        (product_id,),
    )
    db.execute("DELETE FROM products WHERE id = %s", (product_id,))
    for row in instructions:
        try:
            os.remove(os.path.join(config.INSTRUCTIONS_DIR, row["pdf_path"]))
        except FileNotFoundError:
            pass
    return {"ok": True}


@router.post("/products/{product_id}/datasheet")
async def products_datasheet(product_id: int, file: UploadFile = File(...)):
    row = db.fetch_one("SELECT id, datasheet_path FROM products WHERE id = %s", (product_id,))
    if row is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")

    content = await file.read()
    if len(content) > config.MAX_DATASHEET_SIZE:
        raise HTTPException(status_code=413, detail="Файл завеликий")
    if not _is_pdf(content):
        raise HTTPException(status_code=422, detail="Потрібен PDF-файл")

    filename = f"{uuid.uuid4()}.pdf"
    with open(os.path.join(config.DATASHEETS_DIR, filename), "wb") as f:
        f.write(content)

    old = row["datasheet_path"]
    db.execute("UPDATE products SET datasheet_path = %s WHERE id = %s", (filename, product_id))
    if old:
        try:
            os.remove(os.path.join(config.DATASHEETS_DIR, old))
        except FileNotFoundError:
            pass

    return _product_dict(product_id)


# --- Інструкція до техоперації моделі (PDF) ---

@router.post("/products/{product_id}/operations/{op_id}/instruction")
async def instruction_upload(product_id: int, op_id: int, file: UploadFile = File(...)):
    """Завантажити (або замінити) PDF-інструкцію до техоперації моделі.

    Один файл на пару «модель + техоперація»: повторне завантаження перезаписує
    рядок `tech_operation_instruction` і видаляє попередній файл після запису в БД.
    """
    if db.fetch_one("SELECT id FROM products WHERE id = %s", (product_id,)) is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")
    if db.fetch_one("SELECT id FROM tech_operation WHERE id = %s", (op_id,)) is None:
        raise HTTPException(status_code=404, detail="Техоперацію не знайдено")

    content = await file.read()
    if len(content) > config.MAX_INSTRUCTION_SIZE:
        raise HTTPException(status_code=413, detail="Файл завеликий")
    if not _is_pdf(content):
        raise HTTPException(status_code=422, detail="Потрібен PDF-файл")

    filename = f"{uuid.uuid4()}.pdf"
    new_path = os.path.join(config.INSTRUCTIONS_DIR, filename)
    with open(new_path, "wb") as f:
        f.write(content)

    old = None
    try:
        with db.get_pool().connection() as conn:
            with conn.transaction():
                row = conn.execute(
                    "SELECT pdf_path FROM tech_operation_instruction "
                    "WHERE id_product = %s AND id_tech_operation = %s",
                    (product_id, op_id),
                ).fetchone()
                old = row["pdf_path"] if row else None
                conn.execute(
                    """
                    INSERT INTO tech_operation_instruction (id_product, id_tech_operation, pdf_path)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (id_product, id_tech_operation)
                    DO UPDATE SET pdf_path = EXCLUDED.pdf_path
                    """,
                    (product_id, op_id, filename),
                )
    except BaseException:
        try:
            os.remove(new_path)
        except FileNotFoundError:
            pass
        raise

    if old:
        try:
            os.remove(os.path.join(config.INSTRUCTIONS_DIR, old))
        except FileNotFoundError:
            pass

    return {"id_tech_operation": op_id, "instruction_url": _instruction_url(filename)}


@router.delete("/products/{product_id}/operations/{op_id}/instruction")
def instruction_delete(product_id: int, op_id: int):
    row = db.fetch_one(
        "SELECT pdf_path FROM tech_operation_instruction "
        "WHERE id_product = %s AND id_tech_operation = %s",
        (product_id, op_id),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Інструкції для цієї техоперації немає")
    db.execute(
        "DELETE FROM tech_operation_instruction WHERE id_product = %s AND id_tech_operation = %s",
        (product_id, op_id),
    )
    try:
        os.remove(os.path.join(config.INSTRUCTIONS_DIR, row["pdf_path"]))
    except FileNotFoundError:
        pass
    return {"ok": True}


# --- Техпроцес моделі ---

@router.get("/products/{product_id}/process")
def process_get(product_id: int):
    if db.fetch_one("SELECT id FROM products WHERE id = %s", (product_id,)) is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")
    instructions = db.fetch_all(
        """
        SELECT i.id_tech_operation, i.pdf_path
        FROM tech_operation_instruction i
        JOIN tech_process tp
          ON tp.id_product = i.id_product AND tp.id_tech_operation = i.id_tech_operation
        WHERE i.id_product = %s
        ORDER BY tp.position
        """,
        (product_id,),
    )
    return {
        "operations": [r["id_tech_operation"] for r in _process_list(product_id)],
        "instructions": [
            {
                "id_tech_operation": r["id_tech_operation"],
                "instruction_url": _instruction_url(r["pdf_path"]),
            }
            for r in instructions
        ],
    }


@router.put("/products/{product_id}/process")
def process_put(product_id: int, body: ProcessBody):
    if db.fetch_one("SELECT id FROM products WHERE id = %s", (product_id,)) is None:
        raise HTTPException(status_code=404, detail="Модель не знайдено")

    operations = body.operations
    if not operations:
        raise HTTPException(status_code=422, detail="Техпроцес має містити хоча б одну техоперацію")
    if len(set(operations)) != len(operations):
        raise HTTPException(status_code=422, detail="Техоперації в процесі не можуть повторюватися")

    with db.get_pool().connection() as conn:
        with conn.transaction():
            existing = conn.execute(
                "SELECT id FROM tech_operation WHERE id = ANY(%s)", (operations,)
            ).fetchall()
            if len(existing) != len(operations):
                raise HTTPException(status_code=422, detail="Одну з техоперацій не знайдено")

            conn.execute("DELETE FROM tech_process WHERE id_product = %s", (product_id,))
            for position, op_id in enumerate(operations, start=1):
                conn.execute(
                    "INSERT INTO tech_process (id_product, id_tech_operation, position) "
                    "VALUES (%s, %s, %s)",
                    (product_id, op_id, position),
                )
    return {"operations": operations}


# --- Партії ---

@router.get("/batches")
def batches_list():
    rows = db.fetch_all(
        BATCH_PROGRESS_SELECT + " GROUP BY b.id, p.name ORDER BY b.id"
    )
    return [_batch_summary(r) for r in rows]


@router.get("/batches/{batch_id}")
def batches_get(batch_id: int):
    row = db.fetch_one(
        BATCH_PROGRESS_SELECT + " WHERE b.id = %s GROUP BY b.id, p.name", (batch_id,)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Партію не знайдено")
    batch = _batch_summary(row)
    batch["product"] = {"id": row["id_product"], "name": row["product_name"]}
    batch["tech_process"] = _process_list(row["id_product"])
    return batch


@router.post("/batches", status_code=201)
def batches_create(body: BatchCreateBody):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Назва партії не може бути порожньою")
    if body.planned_qty < 0:
        raise HTTPException(status_code=422, detail="План має бути ≥ 0")

    with db.get_pool().connection() as conn:
        with conn.transaction():
            # 0. у моделі має бути хоча б одна техоперація в процесі
            n = conn.execute(
                "SELECT count(*) AS n FROM tech_process WHERE id_product = %s",
                (body.id_product,),
            ).fetchone()["n"]
            if n == 0:
                raise HTTPException(
                    status_code=422, detail="У моделі не задано технологічний процес"
                )

            # 1. закрити відкриту й створити нову
            conn.execute("UPDATE batches SET status = 'closed' WHERE status = 'open'")
            created = conn.execute(
                "INSERT INTO batches (name, id_product, planned_qty, notes) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (name, body.id_product, body.planned_qty, body.notes),
            ).fetchone()
    return batches_get(created["id"])


@router.post("/batches/{batch_id}/open")
def batches_open(batch_id: int):
    if db.fetch_one("SELECT id FROM batches WHERE id = %s", (batch_id,)) is None:
        raise HTTPException(status_code=404, detail="Партію не знайдено")
    with db.get_pool().connection() as conn:
        with conn.transaction():
            conn.execute(
                "UPDATE batches SET status = 'closed' WHERE status = 'open' AND id <> %s",
                (batch_id,),
            )
            conn.execute("UPDATE batches SET status = 'open' WHERE id = %s", (batch_id,))
    return batches_get(batch_id)


@router.post("/batches/close")
def batches_close():
    with db.get_pool().connection() as conn:
        with conn.transaction():
            conn.execute("UPDATE batches SET status = 'closed' WHERE status = 'open'")
    return {"ok": True}


@router.patch("/batches/{batch_id}")
def batches_patch(batch_id: int, body: BatchPatchBody):
    if db.fetch_one("SELECT id FROM batches WHERE id = %s", (batch_id,)) is None:
        raise HTTPException(status_code=404, detail="Партію не знайдено")
    sets = []
    params = []
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Назва партії не може бути порожньою")
        sets.append("name = %s")
        params.append(name)
    if body.planned_qty is not None:
        if body.planned_qty < 0:
            raise HTTPException(status_code=422, detail="План має бути ≥ 0")
        sets.append("planned_qty = %s")
        params.append(body.planned_qty)
    if body.notes is not None:
        sets.append("notes = %s")
        params.append(body.notes)
    if sets:
        params.append(batch_id)
        db.execute(f"UPDATE batches SET {', '.join(sets)} WHERE id = %s", tuple(params))
    return batches_get(batch_id)


# --- Світильники ---

@router.get("/units")
def units_list(q: str = "", id_batch: int | None = None, only_failed: bool = False, page: int = 1):
    page = max(1, page)
    per_page = 50
    offset = (page - 1) * per_page

    where = []
    params = [results.DRIVER_CHARACTERISTIC_ID]
    if q:
        like = f"%{q}%"
        where.append("(u.barcode ILIKE %s OR d.value_text ILIKE %s)")
        params.append(like)
        params.append(like)
    if id_batch is not None:
        where.append("u.id_batch = %s")
        params.append(id_batch)
    if only_failed:
        where.append(
            "EXISTS (SELECT 1 FROM unit_verdicts v WHERE v.id_unit = u.id AND v.is_ok IS FALSE)"
        )
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    rows = db.fetch_all(
        f"""
        SELECT u.id, u.barcode, u.notes, u.created_at,
               b.id AS id_batch, b.name AS batch_name,
               p.id AS id_product, p.name AS product_name,
               d.value_text AS driver_barcode,
               EXISTS (SELECT 1 FROM unit_verdicts v WHERE v.id_unit = u.id AND v.is_ok IS FALSE) AS has_defect
        FROM units u
        JOIN batches b ON b.id = u.id_batch
        JOIN products p ON p.id = b.id_product
        LEFT JOIN results d ON d.id_unit = u.id AND d.id_characteristic = %s
        {where_sql}
        ORDER BY u.id DESC
        LIMIT %s OFFSET %s
        """,
        tuple(params) + (per_page, offset),
    )
    items = [
        {
            "id": r["id"],
            "barcode": r["barcode"],
            "notes": r["notes"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "id_batch": r["id_batch"],
            "batch_name": r["batch_name"],
            "id_product": r["id_product"],
            "product_name": r["product_name"],
            "driver_barcode": r["driver_barcode"],
            "has_defect": r["has_defect"],
        }
        for r in rows
    ]
    return {"items": items, "page": page}


@router.patch("/units/{barcode}")
def units_patch(barcode: str, body: UnitPatchBody):
    row = db.fetch_one("SELECT id FROM units WHERE barcode = %s", (barcode,))
    if row is None:
        raise HTTPException(status_code=404, detail="Штрихкод не знайдено")

    sets = []
    params = []
    if body.barcode is not None:
        new_barcode = body.barcode.strip()
        if not new_barcode:
            raise HTTPException(status_code=422, detail="Штрихкод не може бути порожнім")
        sets.append("barcode = %s")
        params.append(new_barcode)
    if body.notes is not None:
        sets.append("notes = %s")
        params.append(body.notes)
    if sets:
        params.append(row["id"])
        db.execute(f"UPDATE units SET {', '.join(sets)} WHERE id = %s", tuple(params))

    new_barcode = body.barcode.strip() if body.barcode is not None else barcode
    return _card(new_barcode)


@router.put("/units/{barcode}/driver")
def units_driver(barcode: str, body: DriverBody):
    driver = body.value_text.strip()
    if not driver:
        raise HTTPException(status_code=422, detail="Штрихкод драйвера не може бути порожнім")
    if driver == barcode:
        raise HTTPException(status_code=422, detail="Штрихкод драйвера не може збігатися зі штрихкодом світильника")

    row = db.fetch_one("SELECT id FROM units WHERE barcode = %s", (barcode,))
    if row is None:
        raise HTTPException(status_code=404, detail="Штрихкод не знайдено")
    unit_id = row["id"]

    with db.get_pool().connection() as conn:
        with conn.transaction():
            conn.execute(
                "DELETE FROM results WHERE id_characteristic = %s AND value_text = %s AND id_unit <> %s",
                (results.DRIVER_CHARACTERISTIC_ID, driver, unit_id),
            )
            conn.execute(
                """
                INSERT INTO results (id_unit, id_characteristic, value_text)
                VALUES (%s, %s, %s)
                ON CONFLICT (id_unit, id_characteristic)
                DO UPDATE SET value_text = EXCLUDED.value_text, value_number = NULL, tested_at = now()
                """,
                (unit_id, results.DRIVER_CHARACTERISTIC_ID, driver),
            )
    return _card(barcode)


@router.delete("/units/{barcode}")
def units_delete(barcode: str):
    row = db.fetch_one("SELECT id FROM units WHERE barcode = %s", (barcode,))
    if row is None:
        raise HTTPException(status_code=404, detail="Штрихкод не знайдено")
    unit_id = row["id"]

    photo = db.fetch_one(
        "SELECT value_text FROM results WHERE id_unit = %s AND id_characteristic = %s",
        (unit_id, results.PHOTO_CHARACTERISTIC_ID),
    )
    db.execute("DELETE FROM units WHERE id = %s", (unit_id,))

    if photo and photo["value_text"]:
        try:
            os.remove(os.path.join(config.PHOTOS_DIR, photo["value_text"]))
        except FileNotFoundError:
            pass
    return {"ok": True}


# --- Конструктор запитів і SQL-консоль (лише для читання) ---

def _readonly_query(sql, params=None):
    if not config.READONLY_PASSWORD:
        raise HTTPException(status_code=503, detail="Роль лише для читання не налаштована")
    with db.get_readonly_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description] if cur.description else []
            rows = cur.fetchall()
            data = [[r[c] for c in cols] for r in rows]
    return cols, data


def _filters(batch_alias, product_alias, id_batch, id_product):
    clauses = []
    params = []
    if id_batch is not None:
        clauses.append(f"{batch_alias}.id = %s")
        params.append(id_batch)
    if id_product is not None:
        clauses.append(f"{product_alias}.id = %s")
        params.append(id_product)
    return clauses, params


@router.post("/query/builder")
def query_builder(body: QueryBuilderBody):
    cond = body.condition

    if cond in ("failed", "ok"):
        if body.id_characteristic is None:
            raise HTTPException(status_code=422, detail="Оберіть характеристику")
        clauses, params = _filters("b", "p", body.id_batch, body.id_product)
        clauses.append("v.is_ok IS " + ("FALSE" if cond == "failed" else "TRUE"))
        clauses.append("v.id_characteristic = %s")
        params.append(body.id_characteristic)
        sql = f"""
            SELECT u.barcode AS barcode, b.name AS batch_name, p.name AS product_name,
                   v.characteristic_name, v.value, v.unit, v.min_value, v.max_value, v.is_ok
            FROM unit_verdicts v
            JOIN units u ON u.id = v.id_unit
            JOIN batches b ON b.id = v.id_batch
            JOIN products p ON p.id = v.id_product
            WHERE {" AND ".join(clauses)}
            ORDER BY v.tested_at DESC
        """
        cols = ["barcode", "batch", "model", "characteristic", "value", "unit", "min", "max", "is_ok"]

    elif cond in ("greater", "less"):
        if body.id_characteristic is None or body.value is None:
            raise HTTPException(status_code=422, detail="Оберіть характеристику та значення")
        clauses, params = _filters("b", "p", body.id_batch, body.id_product)
        clauses.append("r.id_characteristic = %s")
        params.append(body.id_characteristic)
        clauses.append("r.value_number " + (">" if cond == "greater" else "<") + " %s")
        params.append(body.value)
        sql = f"""
            SELECT u.barcode AS barcode, b.name AS batch_name, p.name AS product_name,
                   c.name AS characteristic_name, r.value_number AS value, c.unit,
                   v.min_value, v.max_value, v.is_ok
            FROM results r
            JOIN tech_characteristics c ON c.id = r.id_characteristic
            JOIN units u ON u.id = r.id_unit
            JOIN batches b ON b.id = u.id_batch
            JOIN products p ON p.id = b.id_product
            LEFT JOIN unit_verdicts v ON v.id_unit = u.id AND v.id_characteristic = c.id
            WHERE {" AND ".join(clauses)}
            ORDER BY r.tested_at DESC
        """
        cols = ["barcode", "batch", "model", "characteristic", "value", "unit", "min", "max", "is_ok"]

    elif cond == "not_passed":
        if body.id_tech_operation is None:
            raise HTTPException(status_code=422, detail="Оберіть техоперацію")
        clauses, extra = _filters("b", "p", body.id_batch, body.id_product)
        params = [body.id_tech_operation]
        params.extend(extra)
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM results r JOIN tech_characteristics c "
            "ON c.id = r.id_characteristic WHERE r.id_unit = u.id AND c.id_tech_operation = %s)"
        )
        params.append(body.id_tech_operation)
        sql = f"""
            SELECT u.barcode AS barcode, b.name AS batch_name, p.name AS product_name,
                   o.name AS operation_name
            FROM units u
            JOIN batches b ON b.id = u.id_batch
            JOIN products p ON p.id = b.id_product
            JOIN tech_process tp ON tp.id_product = b.id_product AND tp.id_tech_operation = %s
            JOIN tech_operation o ON o.id = tp.id_tech_operation
            WHERE {" AND ".join(clauses)}
            ORDER BY u.id
        """
        cols = ["barcode", "batch", "model", "operation"]

    else:
        raise HTTPException(status_code=422, detail="Невідома умова фільтра")

    result_cols, rows = _readonly_query(sql, params)
    return {"columns": cols, "rows": [[_jsonable(c) for c in r] for r in rows]}


@router.post("/query/sql")
def query_sql(body: SqlBody):
    sql_text = (body.sql or "").strip()
    if not sql_text:
        raise HTTPException(status_code=400, detail="Введіть SQL-запит")
    if not sql_text.lstrip().lower().startswith("select"):
        raise HTTPException(status_code=400, detail="Дозволено лише SELECT")
    if not config.READONLY_PASSWORD:
        raise HTTPException(status_code=503, detail="Роль лише для читання не налаштована")

    wrapped = f"SELECT * FROM ({sql_text}) AS q LIMIT {config.SQL_MAX_ROWS}"
    try:
        with db.get_readonly_pool().connection() as conn:
            conn.execute("BEGIN READ ONLY")
            try:
                conn.execute(f"SET LOCAL statement_timeout = '{config.SQL_TIMEOUT}'")
                with conn.cursor() as cur:
                    cur.execute(wrapped)
                    rows = cur.fetchall()
                    cols = [d.name for d in cur.description] if cur.description else []
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
    except pgerrors.QueryCanceled:
        raise HTTPException(status_code=400, detail="Запит перевищив таймаут (3 с)")
    except pgerrors.ReadOnlySqlTransaction:
        raise HTTPException(status_code=400, detail="Запит намагається змінити дані (лише читання)")
    except pgerrors.SyntaxError:
        raise HTTPException(status_code=400, detail="Синтаксична помилка в SQL")
    except pgerrors.ProgrammingError as e:
        raise HTTPException(status_code=400, detail=f"Помилка в запиті: {e}")

    return {"columns": cols, "rows": [[_jsonable(r[c]) for c in cols] for r in rows]}





