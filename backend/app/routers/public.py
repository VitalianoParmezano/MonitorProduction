"""Публічні ендпоінти (без автентифікації): техоперації, партія, картка, результати."""
import os
import uuid

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .. import config, db, results, z2m

router = APIRouter()


# --- Допоміжні функції ---

def _num(v):
    return float(v) if v is not None else None


def _iso(dt):
    return dt.isoformat() if dt is not None else None


def _photo_url(value_text):
    return f"/uploads/photos/{value_text}" if value_text else None


def _datasheet_url(path):
    return f"/uploads/datasheets/{path}" if path else None


def _detect_image_ext(content: bytes) -> str | None:
    if content[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if content[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return ".webp"
    return None


CARD_HEADER_QUERY = """
SELECT u.id, u.barcode, u.notes, u.created_at,
       b.id AS id_batch, b.name AS batch_name, b.status AS batch_status,
       p.id AS id_product, p.name AS product_name, p.datasheet_path
FROM units u
JOIN batches b  ON b.id = u.id_batch
JOIN products p ON p.id = b.id_product
WHERE u.barcode = %s AND (%s::BIGINT IS NULL OR u.id_batch = %s)
ORDER BY u.id DESC
LIMIT 1
"""

CARD_PROCESS_QUERY = """
SELECT tp.position, o.id AS id_tech_operation, o.name AS operation_name,
       c.id AS id_characteristic, c.name AS characteristic_name, c.unit,
       pl.min_value, pl.max_value,
       r.value_number, r.value_text, r.tested_at,
       v.is_ok
FROM tech_process tp
JOIN tech_operation o       ON o.id = tp.id_tech_operation
JOIN tech_characteristics c ON c.id_tech_operation = o.id
LEFT JOIN product_limits pl ON pl.id_product = tp.id_product AND pl.id_characteristic = c.id
LEFT JOIN results r         ON r.id_characteristic = c.id AND r.id_unit = %s
LEFT JOIN unit_verdicts v   ON v.id_unit = %s AND v.id_characteristic = c.id
WHERE tp.id_product = %s
ORDER BY tp.position, c.id
"""

CARD_EXTRA_QUERY = """
SELECT o.id AS id_tech_operation, o.name AS operation_name,
       c.id AS id_characteristic, c.name AS characteristic_name, c.unit,
       pl.min_value, pl.max_value,
       r.value_number, r.value_text, r.tested_at,
       v.is_ok
FROM results r
JOIN tech_characteristics c ON c.id = r.id_characteristic
JOIN tech_operation o       ON o.id = c.id_tech_operation
LEFT JOIN product_limits pl ON pl.id_product = %s AND pl.id_characteristic = c.id
LEFT JOIN unit_verdicts v   ON v.id_unit = %s AND v.id_characteristic = c.id
WHERE r.id_unit = %s
  AND o.id NOT IN (SELECT id_tech_operation FROM tech_process WHERE id_product = %s)
ORDER BY o.id, c.id
"""


def _characteristic_dict(r) -> dict:
    return {
        "id_characteristic": r["id_characteristic"],
        "name": r["characteristic_name"],
        "unit": r["unit"],
        "min_value": _num(r["min_value"]),
        "max_value": _num(r["max_value"]),
        "value_number": _num(r["value_number"]),
        "value_text": r["value_text"],
        "photo_url": (
            _photo_url(r["value_text"])
            if r["id_characteristic"] == results.PHOTO_CHARACTERISTIC_ID
            else None
        ),
        "is_ok": r["is_ok"],
        "tested_at": _iso(r["tested_at"]),
    }


def _extra_dict(r) -> dict:
    d = _characteristic_dict(r)
    d["id_tech_operation"] = r["id_tech_operation"]
    d["operation_name"] = r["operation_name"]
    return d


def _card(barcode: str, id_batch: int | None = None) -> dict:
    """Повна картка світильника за штрихкодом (формат розділу 7 README)."""
    row = db.fetch_one(CARD_HEADER_QUERY, (barcode, id_batch, id_batch))
    if row is None:
        raise HTTPException(status_code=404, detail="Штрихкод не знайдено")

    id_unit = row["id"]
    id_product = row["id_product"]

    process_rows = db.fetch_all(CARD_PROCESS_QUERY, (id_unit, id_unit, id_product))
    extra_rows = db.fetch_all(CARD_EXTRA_QUERY, (id_product, id_unit, id_unit, id_product))

    tech_process = []
    current = None
    for r in process_rows:
        if current is None or current["id_tech_operation"] != r["id_tech_operation"]:
            current = {
                "id_tech_operation": r["id_tech_operation"],
                "name": r["operation_name"],
                "position": r["position"],
                "characteristics": [],
            }
            tech_process.append(current)
        current["characteristics"].append(_characteristic_dict(r))

    return {
        "id": row["id"],
        "barcode": row["barcode"],
        "notes": row["notes"],
        "created_at": _iso(row["created_at"]),
        "batch": {"id": row["id_batch"], "name": row["batch_name"], "status": row["batch_status"]},
        "product": {
            "id": row["id_product"],
            "name": row["product_name"],
            "datasheet_url": _datasheet_url(row["datasheet_path"]),
            "tech_process": tech_process,
        },
        "extra_results": [_extra_dict(r) for r in extra_rows],
    }


BATCH_PROGRESS_SELECT = """
SELECT b.id, b.name, b.id_product, p.name AS product_name,
       b.planned_qty, b.defect_count, b.status, b.notes, b.created_at,
       count(u.id) AS started,
       count(*) FILTER (WHERE up.is_done) AS done
FROM batches b
JOIN products p ON p.id = b.id_product
LEFT JOIN units u ON u.id_batch = b.id
LEFT JOIN unit_progress up ON up.id_unit = u.id
"""


def _batch_summary(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "id_product": row["id_product"],
        "product_name": row["product_name"],
        "planned_qty": row["planned_qty"],
        "status": row["status"],
        "notes": row["notes"],
        "created_at": _iso(row["created_at"]),
        "started": row["started"],
        "done": row["done"],
        "with_defect": row["defect_count"],
        # План вичерпано: новий світильник не створиться (правило в results.py).
        # Прапорець віддаємо фронтенду, щоб він не рахував це правило сам.
        "is_plan_full": results.is_plan_full(row["planned_qty"], row["started"]),
    }


def _process_list(id_product: int) -> list:
    rows = db.fetch_all(
        """
        SELECT tp.id_tech_operation, o.name, tp.position
        FROM tech_process tp
        JOIN tech_operation o ON o.id = tp.id_tech_operation
        WHERE tp.id_product = %s
        ORDER BY tp.position
        """,
        (id_product,),
    )
    return [
        {"id_tech_operation": r["id_tech_operation"], "name": r["name"], "position": r["position"]}
        for r in rows
    ]


def _current_batch() -> dict | None:
    row = db.fetch_one(BATCH_PROGRESS_SELECT + " WHERE b.status = 'open' GROUP BY b.id, p.name")
    if row is None:
        return None
    batch = _batch_summary(row)
    batch["product"] = {"id": row["id_product"], "name": row["product_name"]}
    batch["tech_process"] = _process_list(row["id_product"])
    return batch


# --- Тіла запитів ---

class ResultValue(BaseModel):
    id_characteristic: int
    value_number: float | None = None
    value_text: str | None = None


class ResultsBody(BaseModel):
    barcode: str
    id_tech_operation: int
    values: list[ResultValue]


class PatchUnitNotesBody(BaseModel):
    notes: str | None = None


# --- Техоперації ---

@router.get("/api/tech-operations")
def tech_operations():
    rows = db.fetch_all(
        """
        SELECT o.id, o.name, c.id AS cid, c.name AS cname, c.unit
        FROM tech_operation o
        LEFT JOIN tech_characteristics c ON c.id_tech_operation = o.id
        ORDER BY o.id, c.id
        """
    )
    grouped = {}
    for r in rows:
        op = grouped.setdefault(r["id"], {"id": r["id"], "name": r["name"], "characteristics": []})
        if r["cid"] is not None:
            op["characteristics"].append({"id": r["cid"], "name": r["cname"], "unit": r["unit"]})
    return list(grouped.values())


@router.get("/api/tech-operations/{op_id}")
def tech_operation(op_id: int):
    op = db.fetch_one("SELECT id, name FROM tech_operation WHERE id = %s", (op_id,))
    if op is None:
        raise HTTPException(status_code=404, detail="Техоперацію не знайдено")
    chars = db.fetch_all(
        "SELECT id, name, unit FROM tech_characteristics WHERE id_tech_operation = %s ORDER BY id",
        (op_id,),
    )
    first = db.fetch_one(
        """
        SELECT tp.id_tech_operation
        FROM batches b
        JOIN tech_process tp ON tp.id_product = b.id_product
        WHERE b.status = 'open'
        ORDER BY tp.position
        LIMIT 1
        """
    )
    batch = _current_batch()
    instruction = None
    if batch:
        instruction = db.fetch_one(
            """
            SELECT pdf_path
            FROM tech_operation_instruction
            WHERE id_product = %s AND id_tech_operation = %s
            """,
            (batch["id_product"], op_id),
        )
    return {
        "id": op["id"],
        "name": op["name"],
        "characteristics": [
            {"id": c["id"], "name": c["name"], "unit": c["unit"]} for c in chars
        ],
        "is_first_for_open_batch": first is not None and first["id_tech_operation"] == op_id,
        "batch": batch,
        "instruction_url": f"/uploads/instructions/{instruction['pdf_path']}" if instruction else None,
    }


# --- Робочі місця ---

@router.get("/api/workstations/{number}")
def workstation(number: int):
    """Робоче місце це позиція техоперації в техпроцесі моделі відкритої партії."""
    if number <= 0:
        raise HTTPException(status_code=404, detail="Робоче місце не знайдено")
    row = db.fetch_one(
        """
        SELECT b.id AS id_batch, b.name AS batch_name,
               p.id AS id_product, p.name AS product_name,
               tp.id_tech_operation, tp.position, o.name AS operation_name
        FROM batches b
        JOIN products p ON p.id = b.id_product
        LEFT JOIN tech_process tp ON tp.id_product = b.id_product AND tp.position = %s
        LEFT JOIN tech_operation o ON o.id = tp.id_tech_operation
        WHERE b.status = 'open'
        """,
        (number,),
    )
    if row is None:
        raise HTTPException(status_code=409, detail="Немає відкритої партії")
    if row["id_tech_operation"] is None:
        raise HTTPException(status_code=404, detail="Робоче місце не знайдено")
    return {
        "number": number,
        "id_tech_operation": row["id_tech_operation"],
        "name": row["operation_name"],
        "position": row["position"],
        "batch": {"id": row["id_batch"], "name": row["batch_name"]},
        "product": {"id": row["id_product"], "name": row["product_name"]},
    }


# --- Партія ---

@router.get("/api/batches/current")
def current_batch():
    return _current_batch()


# --- Картка світильника ---

@router.get("/api/units/{barcode}")
def get_unit(barcode: str, id_batch: int | None = None):
    return _card(barcode, id_batch)


@router.patch("/api/units/{barcode}")
def patch_unit_notes(barcode: str, body: PatchUnitNotesBody):
    row = db.fetch_one("SELECT id FROM units WHERE barcode = %s", (barcode,))
    if row is None:
        raise HTTPException(status_code=404, detail="Штрихкод не знайдено")
    db.execute("UPDATE units SET notes = %s WHERE id = %s", (body.notes, row["id"]))
    return _card(barcode)


# --- Zigbee2MQTT: живі дані зі смартметра ---

@router.get("/api/z2m/live")
def z2m_live():
    """Останні стани пристроїв із MQTT-підписника (z2m.py)."""
    return z2m.snapshot()


@router.get("/api/z2m/electrical")
def z2m_electrical():
    """Поточні напруга/струм смартметра для екрана техоперації (розділ 11 README).

    Значення повертаються в одиницях характеристик, ключі — id характеристик,
    тому фронтенд не знає ні назв полів Z2M, ні множників.
    """
    return z2m.electrical_snapshot()


@router.get("/api/z2m/sensors/{group}")
def z2m_sensors(group: str):
    """Показники групи пристроїв (meter, ground, ...) для екрана техоперації.

    Групи описані в `z2m.SENSOR_GROUPS`: кожна знає свою змінну з моделлю
    (`Z2M_METER_MODEL`, `Z2M_GROUND_MODEL`, ...) і те, як поля пристрою
    перетворюються на id характеристик. Ключі `values` — id характеристик,
    тому сторінка не знає ні назв полів Z2M, ні множників.
    """
    if group not in z2m.SENSOR_GROUPS:
        raise HTTPException(
            status_code=404,
            detail=f"Невідома група показників «{group}»; доступні: {', '.join(z2m.SENSOR_GROUPS)}",
        )
    return z2m.sensor_snapshot(group)


# --- Результати ---

@router.post("/api/results")
def post_results(body: ResultsBody):
    with db.get_pool().connection() as conn:
        with conn.transaction():
            unit_id = results.record_operation(
                conn,
                body.barcode,
                body.id_tech_operation,
                [v.model_dump() for v in body.values],
            )
            row = conn.execute("SELECT id_batch FROM units WHERE id = %s", (unit_id,)).fetchone()
            id_batch = row["id_batch"]
    return _card(body.barcode.strip(), id_batch)


@router.post("/api/results/photo")
async def post_photo(
    barcode: str = Form(...),
    id_characteristic: int = Form(...),
    photo: UploadFile = File(...),
):
    char = db.fetch_one(
        "SELECT id, id_tech_operation, name, unit FROM tech_characteristics WHERE id = %s",
        (id_characteristic,),
    )
    if char is None:
        raise HTTPException(status_code=404, detail="Характеристику не знайдено")
    if char["unit"] is not None:
        raise HTTPException(status_code=422, detail="Ця характеристика числова, фото не приймається")

    content = await photo.read()
    if len(content) > config.MAX_PHOTO_SIZE:
        raise HTTPException(status_code=413, detail="Файл завеликий")
    ext = _detect_image_ext(content)
    if ext is None:
        raise HTTPException(status_code=422, detail="Невірний формат фото (JPEG/PNG/WebP)")

    filename = f"{uuid.uuid4()}{ext}"
    new_path = os.path.join(config.PHOTOS_DIR, filename)
    with open(new_path, "wb") as f:
        f.write(content)

    electrical = z2m.read_electrical_params()
    id_tech_operation = char["id_tech_operation"]

    old_path = None
    try:
        with db.get_pool().connection() as conn:
            with conn.transaction():
                unit_id = results.resolve_unit(conn, barcode, id_tech_operation)
                unit_row = conn.execute("SELECT id_batch FROM units WHERE id = %s", (unit_id,)).fetchone()
                id_batch = unit_row["id_batch"]
                old = conn.execute(
                    "SELECT value_text FROM results WHERE id_unit = %s AND id_characteristic = %s",
                    (unit_id, id_characteristic),
                ).fetchone()
                old_path = old["value_text"] if old else None
                results.write_photo_result(conn, unit_id, id_characteristic, filename)
                if electrical:
                    results.write_electrical_values(conn, unit_id, id_tech_operation, electrical)
                    if results.has_defect_event(conn, unit_id, id_tech_operation, list(electrical)):
                        results.increment_batch_defect_count(conn, unit_id)
                # Фото останньої техоперації робить світильник готовим: якщо план
                # виконано, партія закривається сама (розділ 5 README).
                results.close_batch_if_finished(conn, unit_id)
    except BaseException:
        try:
            os.remove(new_path)
        except FileNotFoundError:
            pass
        raise

    if old_path:
        try:
            os.remove(os.path.join(config.PHOTOS_DIR, old_path))
        except FileNotFoundError:
            pass

    return _card(barcode.strip(), id_batch)
