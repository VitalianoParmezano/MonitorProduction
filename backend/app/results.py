"""Запис результатів: одна транзакція на техоперацію, перевірка типів характеристик.

Спільна логіка для всіх техоперацій (POST /api/results і POST /api/results/photo).
Обробники в routers/public.py лише розбирають тіло запиту й викликають функції звідси.
"""
import math

from fastapi import HTTPException

# Фіксовані id характеристик (розділ 5 DATABASE.md): на них посилається код.
DRIVER_CHARACTERISTIC_ID = 1
PHOTO_CHARACTERISTIC_ID = 4

MAX_BARCODE_LEN = 128


def _clean_barcode(barcode) -> str:
    barcode = (barcode or "").strip()
    if not barcode:
        raise HTTPException(status_code=422, detail="Штрихкод не може бути порожнім")
    if len(barcode) > MAX_BARCODE_LEN:
        raise HTTPException(
            status_code=422, detail=f"Штрихкод має бути не довший за {MAX_BARCODE_LEN} символів"
        )
    return barcode


def _operation_name(conn, id_tech_operation) -> str:
    row = conn.execute(
        "SELECT name FROM tech_operation WHERE id = %s", (id_tech_operation,)
    ).fetchone()
    return row["name"] if row is not None else "?"


def _product_name(conn, id_product) -> str:
    row = conn.execute("SELECT name FROM products WHERE id = %s", (id_product,)).fetchone()
    return row["name"] if row is not None else "?"


def ensure_operation(conn, id_tech_operation) -> None:
    row = conn.execute(
        "SELECT id FROM tech_operation WHERE id = %s", (id_tech_operation,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Техоперацію не знайдено")


def resolve_unit(conn, barcode: str, id_tech_operation: int) -> int:
    """Визначити світильник за штрихкодом або створити, якщо дозволено.

    Повертає id світильника. Створює його лише коли ця техоперація перша
    в техпроцесі моделі відкритої партії (правило розділу 5 README).
    """
    barcode = _clean_barcode(barcode)

    row = conn.execute(
        """
        SELECT u.id, b.id_product
        FROM units u
        JOIN batches b ON b.id = u.id_batch
        WHERE u.barcode = %s
        """,
        (barcode,),
    ).fetchone()

    if row is not None:
        unit_id = row["id"]
        id_product = row["id_product"]
        in_process = conn.execute(
            "SELECT 1 FROM tech_process WHERE id_product = %s AND id_tech_operation = %s",
            (id_product, id_tech_operation),
        ).fetchone()
        if in_process is None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Техоперація «{_operation_name(conn, id_tech_operation)}» "
                    f"не передбачена техпроцесом моделі «{_product_name(conn, id_product)}»"
                ),
            )
        return unit_id

    # Світильника немає: створити можна лише першою техоперацією відкритої партії.
    first = conn.execute(
        """
        SELECT tp.id_tech_operation, b.id AS id_batch
        FROM batches b
        JOIN tech_process tp ON tp.id_product = b.id_product
        WHERE b.status = 'open'
        ORDER BY tp.position
        LIMIT 1
        """
    ).fetchone()

    if first is None:
        raise HTTPException(status_code=409, detail="Немає відкритої партії")
    if first["id_tech_operation"] != id_tech_operation:
        raise HTTPException(status_code=404, detail="Штрихкод не знайдено")

    return conn.execute(
        "INSERT INTO units (barcode, id_batch) VALUES (%s, %s) RETURNING id",
        (barcode, first["id_batch"]),
    ).fetchone()["id"]




def record_operation(conn, barcode: str, id_tech_operation: int, values: list) -> int:
    """Записати результати однієї техоперації (conn уже в транзакції).

    values: список dict з полями id_characteristic та value_number/value_text.
    Повертає id світильника.
    """
    ensure_operation(conn, id_tech_operation)
    chars = _characteristics_by_id(conn, id_tech_operation)
    unit_id = resolve_unit(conn, barcode, id_tech_operation)
    barcode = _clean_barcode(barcode)

    # 1. Перевірка всіх значень до запису.
    for value in values:
        cid = value.get("id_characteristic")
        char = chars.get(cid)
        if char is None:
            raise HTTPException(
                status_code=409, detail="Характеристика не належить цій техоперації"
            )
        num = value.get("value_number")
        txt = value.get("value_text")

        if char["unit"] is not None:
            if num is None or txt is not None:
                raise HTTPException(
                    status_code=422, detail=f"Характеристика «{char['name']}» потребує число"
                )
            _validate_numeric(num)
        else:
            if txt is None or num is not None:
                raise HTTPException(
                    status_code=422, detail=f"Характеристика «{char['name']}» потребує текст"
                )
            txt = str(txt).strip()
            if not txt:
                raise HTTPException(
                    status_code=422, detail=f"Характеристика «{char['name']}» потребує текст"
                )
            if cid == DRIVER_CHARACTERISTIC_ID and txt == barcode:
                raise HTTPException(
                    status_code=422,
                    detail="Штрихкод драйвера не може збігатися зі штрихкодом світильника",
                )

    # 2. Запис (одна транзакція).
    for value in values:
        cid = value["id_characteristic"]
        char = chars[cid]
        num = value.get("value_number")
        txt = value.get("value_text")

        if char["unit"] is not None:
            conn.execute(
                """
                INSERT INTO results (id_unit, id_characteristic, value_number)
                VALUES (%s, %s, %s)
                ON CONFLICT (id_unit, id_characteristic)
                DO UPDATE SET value_number = EXCLUDED.value_number, value_text = NULL, tested_at = now()
                """,
                (unit_id, cid, num),
            )
        else:
            if cid == DRIVER_CHARACTERISTIC_ID:
                # Спершу зняти драйвер з іншого світильника.
                conn.execute(
                    "DELETE FROM results WHERE id_characteristic = %s AND value_text = %s AND id_unit <> %s",
                    (DRIVER_CHARACTERISTIC_ID, txt, unit_id),
                )
            conn.execute(
                """
                INSERT INTO results (id_unit, id_characteristic, value_text)
                VALUES (%s, %s, %s)
                ON CONFLICT (id_unit, id_characteristic)
                DO UPDATE SET value_text = EXCLUDED.value_text, value_number = NULL, tested_at = now()
                """,
                (unit_id, cid, txt),
            )

    return unit_id


def write_photo_result(conn, unit_id: int, id_characteristic: int, photo_path: str) -> None:
    """Записати шлях до фото (характеристика 4)."""
    conn.execute(
        """
        INSERT INTO results (id_unit, id_characteristic, value_text)
        VALUES (%s, %s, %s)
        ON CONFLICT (id_unit, id_characteristic)
        DO UPDATE SET value_text = EXCLUDED.value_text, value_number = NULL, tested_at = now()
        """,
        (unit_id, id_characteristic, photo_path),
    )


def write_electrical_values(conn, unit_id: int, id_tech_operation: int, params: dict) -> None:
    """Записати електричні параметри (числові характеристики техоперації)."""
    chars = _characteristics_by_id(conn, id_tech_operation)
    for cid, value in params.items():
        char = chars.get(cid)
        if char is None or char["unit"] is None:
            continue  # лише числові характеристики цієї техоперації
        _validate_numeric(value)
        conn.execute(
            """
            INSERT INTO results (id_unit, id_characteristic, value_number)
            VALUES (%s, %s, %s)
            ON CONFLICT (id_unit, id_characteristic)
            DO UPDATE SET value_number = EXCLUDED.value_number, value_text = NULL, tested_at = now()
            """,
            (unit_id, cid, value),
        )


def _characteristics_by_id(conn, id_tech_operation) -> dict:
    rows = conn.execute(
        "SELECT id, name, unit FROM tech_characteristics WHERE id_tech_operation = %s ORDER BY id",
        (id_tech_operation,),
    ).fetchall()
    return {r["id"]: r for r in rows}


def _validate_numeric(value) -> None:
    if not math.isfinite(value) or value < 0:
        raise HTTPException(status_code=422, detail="Значення має бути числом ≥ 0")
