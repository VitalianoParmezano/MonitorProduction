"""Підписник Zigbee2MQTT: читає стани пристроїв і кешує останнє повідомлення.

Брокер і шлюз уже в стеку (розділ 11 README). Цей модуль тримає фонову
підписку на `zigbee2mqtt/+` (стан кожного пристрою) і
`zigbee2mqtt/+/availability` (онлайн/офлайн), зберігає останній payload у
пам'яті й віддає його двома шляхами:

  * read_electrical_params() — свіжі напруга/струм смартметра як
    {id_characteristic: значення}; викликається під час запису фото,
  * snapshot() — знімок усіх пристроїв для GET /api/z2m/live.

Застарілі дані (старші за Z2M_STALE_SECONDS) або офлайн-пристрій повертають
None, щоб не записувати старі значення замість свіжих (README §11).
"""

import asyncio
import json
import logging
import threading
from datetime import datetime, timezone

import aiomqtt

from . import config

# Логер сам собі ставить StreamHandler рівня DEBUG, щоб debug-рядки було видно
# в `docker compose logs backend` незалежно від налаштувань логування uvicorn.
logger = logging.getLogger("z2m")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.DEBUG)
logger.propagate = False

# Поля смартметра -> (id характеристики техоперації 4, множник у одиницю характеристики).
# Конвертер smart_meter.js публікує напругу в мВ і струм у мА, тому 0.001 -> В/А.
# Якщо пристрій надсилає вже вольти/ампери, заміни множник на 1.0.
METER_FIELDS = {
    "voltage": (5, 0.001),
    "current": (6, 0.001),
}

_cache: dict[str, dict] = {}
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _store(topic: str, payload: bytes) -> None:
    """Розібрати одне MQTT-повідомлення і покласти його в кеш."""
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        logger.debug("Z2M: не-UTF8 payload у %s", topic)
        return

    base = config.MQTT_BASE_TOPIC
    if not topic.startswith(base + "/"):
        return
    parts = topic[len(base) + 1:].split("/")
    if not parts or not parts[0]:
        return
    friendly_name = parts[0]
    kind = parts[1] if len(parts) > 1 else "state"

    if kind == "availability":
        try:
            state = json.loads(text).get("state")
        except (json.JSONDecodeError, AttributeError):
            state = text.strip()
        with _lock:
            entry = _cache.setdefault(friendly_name, {"values": {}, "online": None, "received_at": None})
            entry["online"] = state == "online"
            entry["received_at"] = _now()
        logger.debug("Z2M: %s availability=%r", friendly_name, state)
        return

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.debug("Z2M: не-JSON повідомлення у %s: %s", topic, text[:200])
        return
    if not isinstance(data, dict):
        logger.debug("Z2M: payload у %s не об'єкт: %r", topic, data)
        return

    with _lock:
        entry = _cache.setdefault(friendly_name, {"values": {}, "online": None, "received_at": None})
        entry["values"] = data
        entry["online"] = True
        entry["received_at"] = _now()
    logger.debug("Z2M: %s -> %s", friendly_name, json.dumps(data, ensure_ascii=False)[:300])


def snapshot() -> dict:
    """Знімок усіх пристроїв із кешу (для GET /api/z2m/live)."""
    now = _now()
    devices = []
    with _lock:
        for name in sorted(_cache):
            entry = _cache[name]
            received_at = entry.get("received_at")
            age = (now - received_at).total_seconds() if received_at else None
            devices.append({
                "friendly_name": name,
                "online": entry.get("online"),
                "stale": age is None or age > config.Z2M_STALE_SECONDS,
                "age_seconds": round(age, 1) if age is not None else None,
                "received_at": received_at.isoformat() if received_at else None,
                "values": entry.get("values", {}),
            })
    return {"stale_after_seconds": config.Z2M_STALE_SECONDS, "devices": devices}


def _pick_meter() -> dict | None:
    """Обрати запис смартметра: явно заданий або перший із полями напруги/струму."""
    with _lock:
        if config.Z2M_METER_DEVICE:
            return _cache.get(config.Z2M_METER_DEVICE)
        for entry in _cache.values():
            if any(k in entry.get("values", {}) for k in METER_FIELDS):
                return entry
        return None


def read_electrical_params() -> dict[int, float] | None:
    """Свіжі напруга/струм смартметра як {id_characteristic: значення}.

    Повертає None, якщо смартметр не бачили, він офлайн або дані застарілі,
    щоб не записати старі значення замість свіжих.
    """
    entry = _pick_meter()
    if entry is None:
        logger.debug("Z2M: read_electrical_params -> None (смартметр не знайдено)")
        return None

    received_at = entry.get("received_at")
    if received_at is None:
        logger.debug("Z2M: read_electrical_params -> None (немає жодного повідомлення)")
        return None

    age = (_now() - received_at).total_seconds()
    if entry.get("online") is False:
        logger.debug("Z2M: read_electrical_params -> None (пристрій офлайн, age=%.1fс)", age)
        return None
    if age > config.Z2M_STALE_SECONDS:
        logger.debug("Z2M: read_electrical_params -> None (дані застаріли, age=%.1fс)", age)
        return None

    values = entry.get("values", {})
    result: dict[int, float] = {}
    for field, (cid, scale) in METER_FIELDS.items():
        raw = values.get(field)
        if raw is None:
            continue
        try:
            value = float(raw) * scale
        except (TypeError, ValueError):
            logger.debug("Z2M: поле %s=%r не є числом", field, raw)
            continue
        result[cid] = value
        logger.debug("Z2M: %s: raw=%r -> %s", field, raw, value)

    if not result:
        logger.debug(
            "Z2M: read_electrical_params -> None (немає полів %s у %s)",
            list(METER_FIELDS), values,
        )
        return None
    logger.debug("Z2M: read_electrical_params -> %s", result)
    return result


async def run_forever() -> None:
    """Фонова підписка на брокер із автоперепідключенням (запускає lifespan)."""
    if not config.MQTT_ENABLED:
        logger.info("Z2M: MQTT вимкнено (MQTT_ENABLED)")
        return

    base = config.MQTT_BASE_TOPIC
    logger.info(
        "Z2M: підписник стартує: %s:%s, топіки %s/+ і %s/+/availability",
        config.MQTT_HOST, config.MQTT_PORT, base, base,
    )

    while True:
        try:
            async with aiomqtt.Client(
                hostname=config.MQTT_HOST,
                port=config.MQTT_PORT,
                username=config.MQTT_USER or None,
                password=config.MQTT_PASSWORD or None,
            ) as client:
                await client.subscribe(f"{base}/+")
                await client.subscribe(f"{base}/+/availability")
                logger.info("Z2M: підключено до брокера %s:%s", config.MQTT_HOST, config.MQTT_PORT)
                async for message in client.messages:
                    _store(message.topic.value, message.payload)
        except Exception as exc:  # noqa: BLE001 — фонове завдання має жити
            logger.warning("Z2M: помилка підписки (%r); повтор через 5 с", exc)
        await asyncio.sleep(5)
