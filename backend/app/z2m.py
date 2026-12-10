"""Підписник Zigbee2MQTT: читає стани пристроїв і кешує останнє повідомлення.

Брокер і шлюз уже в стеку (розділ 11 README). Цей модуль тримає фонову
підписку на `zigbee2mqtt/+` (стан кожного пристрою),
`zigbee2mqtt/+/availability` (онлайн/офлайн) і `zigbee2mqtt/bridge/devices`
(метадані пристроїв: `model`, `model_id`, `manufacturer`), зберігає останній
payload у пам'яті й віддає його трьома шляхами:

  * read_electrical_params() — свіжі напруга/струм смартметра як
    {id_characteristic: значення}; викликається під час запису фото,
  * electrical_snapshot() — те саме для екрана техоперації
    (GET /api/z2m/electrical): значення в одиницях характеристик плюс
    службова інформація про пристрій і вік даних,
  * snapshot() — знімок усіх пристроїв для GET /api/z2m/live.

Застарілі дані (старші за Z2M_STALE_SECONDS) або офлайн-пристрій повертають
None з read_electrical_params(), щоб не записувати старі значення замість
свіжих (README §11). Для екрана вони не приховуються: екран показує їх із
позначкою «застаріло», щоб оператор бачив, що метр не оновлюється.
Вік даних рахується від останнього стану зі значеннями (values_at), а не від
будь-якого повідомлення: availability після реконнекту не робить старі
показники свіжими.

Смартметр вибирається за моделлю (`Z2M_METER_MODEL` — підрядок без регістру в
`model`/`model_id`); якщо змінна порожня — перший пристрій, що віддає напругу
й струм. Модель береться з `basic` cluster через `zigbee2mqtt/bridge/devices`
(у самому стані її немає), а також із поля `model` у стані — власний конвертер
може публікувати її сам, і це ж дозволяє перевірити вибір емуляцією через
mosquitto_pub. Friendly name для вибору не використовується: це лише назва
пристрою в логах і відповідях API.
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
# Метадані з zigbee2mqtt/bridge/devices (basic cluster): friendly_name -> dict.
_devices: dict[str, dict] = {}
# Ключі вже показаних попереджень, щоб не спамити лог на кожне опитування екрана.
_warned: set[str] = set()
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _new_entry() -> dict:
    # received_at — будь-яке повідомлення (стан або availability), для GET /api/z2m/live;
    # values_at — саме останній стан зі значеннями, за ним рахується свіжість напруги/струму.
    return {"values": {}, "online": None, "received_at": None, "values_at": None}


def _values_age(entry: dict) -> float | None:
    """Вік самих даних пристрою в секундах; None, якщо станів із значеннями ще не було.

    Availability-повідомлення не оновлює цю мітку: інакше після реконнекту
    старі показники виглядали б свіжими і могли потрапити в БД.
    """
    stamp = entry.get("values_at")
    if stamp is None:
        return None
    return (_now() - stamp).total_seconds()


def _expose_properties(exposes) -> set[str]:
    """Усі назви властивостей із definition.exposes (рекурсивно, разом із features)."""
    props: set[str] = set()
    if not isinstance(exposes, list):
        return props
    for item in exposes:
        if not isinstance(item, dict):
            continue
        name = item.get("property") or item.get("name")
        if name:
            props.add(str(name))
        props |= _expose_properties(item.get("features"))
        props |= _expose_properties(item.get("exposes"))
    return props


def _store_bridge(kind: str, text: str) -> None:
    """Службові топіки мосту: перелік пристроїв із basic cluster (model_id).

    Потрібен, щоб вибрати смартметр серед кількох пристроїв за моделлю.
    Payload `bridge/devices` — масив об'єктів, по одному на пристрій.
    """
    if kind != "devices":
        return
    try:
        devices = json.loads(text)
    except json.JSONDecodeError:
        logger.debug("Z2M: bridge/devices — не JSON: %s", text[:200])
        return
    if not isinstance(devices, list):
        logger.debug("Z2M: bridge/devices — не масив: %r", devices)
        return

    fresh: dict[str, dict] = {}
    for device in devices:
        if not isinstance(device, dict):
            continue
        friendly_name = device.get("friendly_name")
        if not friendly_name:
            continue
        definition = device.get("definition")
        if not isinstance(definition, dict):
            definition = {}
        fresh[friendly_name] = {
            # definition.model — назва визначення Z2M, model_id — basic cluster (0x0005).
            "model": definition.get("model") or device.get("model_id"),
            "model_id": device.get("model_id"),
            "manufacturer": device.get("manufacturer"),
            "type": device.get("type"),
            "properties": _expose_properties(definition.get("exposes")),
        }

    with _lock:
        changed = set(_devices) != set(fresh)
        _devices.clear()
        _devices.update(fresh)
    if changed:
        logger.info("Z2M: пристрої в мережі (%d): %s", len(fresh), ", ".join(sorted(fresh)) or "—")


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

    if friendly_name == "bridge":
        _store_bridge(kind, text)
        return

    if kind == "availability":
        try:
            state = json.loads(text).get("state")
        except (json.JSONDecodeError, AttributeError):
            state = text.strip()
        with _lock:
            entry = _cache.setdefault(friendly_name, _new_entry())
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
        entry = _cache.setdefault(friendly_name, _new_entry())
        entry["values"] = data
        entry["online"] = True
        entry["received_at"] = _now()
        entry["values_at"] = entry["received_at"]
    logger.debug("Z2M: %s -> %s", friendly_name, json.dumps(data, ensure_ascii=False)[:300])


def snapshot() -> dict:
    """Знімок усіх пристроїв із кешу (для GET /api/z2m/live)."""
    now = _now()
    devices = []
    with _lock:
        for name in sorted(_cache):
            entry = _cache[name]
            meta = _devices.get(name, {})
            received_at = entry.get("received_at")
            age = (now - received_at).total_seconds() if received_at else None
            values_at = entry.get("values_at")
            devices.append({
                "friendly_name": name,
                "model": _device_model(meta, entry.get("values", {})),
                "model_id": meta.get("model_id"),
                "manufacturer": meta.get("manufacturer"),
                "online": entry.get("online"),
                "stale": age is None or age > config.Z2M_STALE_SECONDS,
                "age_seconds": round(age, 1) if age is not None else None,
                "received_at": received_at.isoformat() if received_at else None,
                "values_age_seconds": round((now - values_at).total_seconds(), 1) if values_at else None,
                "values": entry.get("values", {}),
            })
    return {"stale_after_seconds": config.Z2M_STALE_SECONDS, "devices": devices}


def _warn_once(key: str, message: str, *args) -> None:
    """Попередити один раз на унікальну ситуацію (виклик під _lock)."""
    if key in _warned:
        return
    _warned.add(key)
    logger.warning(message, *args)


def _looks_like_meter(name: str, entry: dict) -> bool:
    """Ознаки смартметра: у стані є напруга/струм або пристрій їх уміє.

    Самі поля voltage/current ще не роблять пристрій метром: їх віддають і
    розетки, і реле. За наявності метаданих (bridge/devices) додатково
    перевіряються exposes визначення Z2M.
    """
    if any(field in entry.get("values", {}) for field in METER_FIELDS):
        return True
    properties = _devices.get(name, {}).get("properties") or set()
    return all(field in properties for field in METER_FIELDS)


def _device_model(meta: dict, values: dict) -> str | None:
    """Модель пристрою: basic cluster (bridge/devices), інакше поле model у стані."""
    for item in (
        meta.get("model"),
        meta.get("model_id"),
        values.get("model"),
        values.get("model_id"),
    ):
        if item:
            return str(item)
    return None


def _has_model_info() -> bool:
    """Чи вже є з чого брати модель: bridge/devices або поле model у самому стані."""
    if _devices:
        return True
    return any(
        entry.get("values", {}).get("model") or entry.get("values", {}).get("model_id")
        for entry in _cache.values()
    )


def _matches_model(name: str, entry: dict, model: str) -> bool:
    """Чи належить пристрій до моделі Z2M_METER_MODEL (підрядок без регістру).

    Джерела: `model`/`model_id` із basic cluster (`zigbee2mqtt/bridge/devices`) і
    однойменні поля в самому стані — власний пристрій може публікувати модель
    сам, і це ж дозволяє перевірити вибір емуляцією через mosquitto_pub.
    """
    meta = _devices.get(name, {})
    values = entry.get("values", {})
    haystack = " ".join(
        str(item or "")
        for item in (
            meta.get("model"),
            meta.get("model_id"),
            values.get("model"),
            values.get("model_id"),
        )
    ).lower()
    return model in haystack


def _meta(name: str) -> dict:
    """Копія метаданих пристрою (basic cluster) для відповіді API."""
    with _lock:
        return dict(_devices.get(name, {}))


def _pick_meter() -> tuple[str, dict] | None:
    """Обрати смартметр за моделлю (Z2M_METER_MODEL); без неї — перший із напругою й струмом."""
    with _lock:
        model = config.Z2M_METER_MODEL.strip().lower()
        filtered = bool(model)
        if filtered and not _has_model_info():
            # Модель ще нізвідки взяти (bridge/devices не прийшов, у стані теж немає):
            # показники не блокуємо — працює авто-пошук, про налаштування кажемо раз.
            _warn_once(
                "no-model-info",
                "Z2M: даних про модель ще немає (bridge/devices або поле model у стані); "
                "Z2M_METER_MODEL=%r поки не застосовується",
                config.Z2M_METER_MODEL.strip(),
            )
            filtered = False

        candidates = []
        for name in sorted(_cache):
            if filtered:
                if not _matches_model(name, _cache[name], model):
                    continue
            elif not _looks_like_meter(name, _cache[name]):
                continue
            candidates.append(name)

        if not candidates:
            if filtered:
                _warn_once(
                    f"no-meter-model:{model}",
                    "Z2M: жоден пристрій не має моделі %r; що бачить бекенд — GET /api/z2m/live",
                    config.Z2M_METER_MODEL.strip(),
                )
            return None
        if filtered:
            # Однакова модель у кількох пристроях: спершу ті, що реально віддають
            # напругу й струм, далі — за алфавітом.
            candidates.sort(key=lambda name: not _looks_like_meter(name, _cache[name]))
        if len(candidates) > 1:
            _warn_once(
                "multi:" + ",".join(candidates),
                "Z2M: під вибір підходять кілька пристроїв (%s); беру %s",
                ", ".join(candidates), candidates[0],
            )
        return candidates[0], _cache[candidates[0]]


def _scaled_values(values: dict) -> dict[int, float]:
    """Поля смартметра в одиницях характеристик: {"voltage": 230500} -> {5: 230.5}."""
    result: dict[int, float] = {}
    for field, (cid, scale) in METER_FIELDS.items():
        raw = values.get(field)
        if raw is None:
            continue
        try:
            result[cid] = float(raw) * scale
        except (TypeError, ValueError):
            logger.debug("Z2M: поле %s=%r не є числом", field, raw)
            continue
        logger.debug("Z2M: %s: raw=%r -> %s", field, raw, result[cid])
    return result


def read_electrical_params() -> dict[int, float] | None:
    """Свіжі напруга/струм смартметра як {id_characteristic: значення}.

    Повертає None, якщо смартметр не бачили, він офлайн або дані застарілі,
    щоб не записати старі значення замість свіжих.
    """
    picked = _pick_meter()
    if picked is None:
        logger.debug("Z2M: read_electrical_params -> None (смартметр не знайдено)")
        return None
    name, entry = picked

    age = _values_age(entry)
    if age is None:
        logger.debug("Z2M: read_electrical_params -> None (%s: ще не було стану зі значеннями)", name)
        return None

    if entry.get("online") is False:
        logger.debug("Z2M: read_electrical_params -> None (%s офлайн, age=%.1fс)", name, age)
        return None
    if age > config.Z2M_STALE_SECONDS:
        logger.debug("Z2M: read_electrical_params -> None (%s: дані застаріли, age=%.1fс)", name, age)
        return None

    result = _scaled_values(entry.get("values", {}))
    if not result:
        logger.debug(
            "Z2M: read_electrical_params -> None (немає полів %s у %s)",
            list(METER_FIELDS), entry.get("values", {}),
        )
        return None
    logger.debug("Z2M: read_electrical_params -> %s", result)
    return result


def electrical_snapshot() -> dict:
    """Показники смартметра для екрана техоперації (GET /api/z2m/electrical).

    На відміну від read_electrical_params() застарілі та офлайн-дані не
    приховуються: екран має показати оператору, що метр не оновлюється.
    Прапорець ``available`` повторює правило запису в БД — True лише тоді,
    коли значення свіжі й пристрій не офлайн. ``received_at`` тут — час
    останнього стану зі значеннями (availability його не оновлює).
    ``model``/``manufacturer`` — з basic cluster (bridge/devices) або з поля
    ``model`` стану, щоб на екрані було видно, з якого саме пристрою числа.
    """
    picked = _pick_meter()
    if picked is None:
        return {
            "available": False,
            "device": None,
            "model": None,
            "manufacturer": None,
            "online": None,
            "stale": True,
            "age_seconds": None,
            "received_at": None,
            "stale_after_seconds": config.Z2M_STALE_SECONDS,
            "values": {},
        }

    name, entry = picked
    meta = _meta(name)
    values_at = entry.get("values_at")
    age = _values_age(entry)
    online = entry.get("online")
    stale = age is None or age > config.Z2M_STALE_SECONDS
    values = _scaled_values(entry.get("values", {}))
    return {
        "available": bool(values) and online is not False and not stale,
        "device": name,
        "model": _device_model(meta, entry.get("values", {})),
        "manufacturer": meta.get("manufacturer"),
        "online": online,
        "stale": stale,
        "age_seconds": round(age, 1) if age is not None else None,
        "received_at": values_at.isoformat() if values_at is not None else None,
        "stale_after_seconds": config.Z2M_STALE_SECONDS,
        "values": {str(cid): value for cid, value in sorted(values.items())},
    }


async def run_forever() -> None:
    """Фонова підписка на брокер із автоперепідключенням (запускає lifespan)."""
    if not config.MQTT_ENABLED:
        logger.info("Z2M: MQTT вимкнено (MQTT_ENABLED)")
        return

    base = config.MQTT_BASE_TOPIC
    logger.info(
        "Z2M: підписник стартує: %s:%s, топіки %s/+ , %s/+/availability і %s/bridge/devices",
        config.MQTT_HOST, config.MQTT_PORT, base, base, base,
    )

    while True:
        try:
            async with aiomqtt.Client(
                hostname=config.MQTT_HOST,
                port=config.MQTT_PORT,
                username=config.MQTT_USER or None,
                password=config.MQTT_PASSWORD or None,
            ) as client:
                # bridge/devices першим: без нього немає model_id/manufacturer для вибору метра.
                await client.subscribe(f"{base}/bridge/devices")
                await client.subscribe(f"{base}/+")
                await client.subscribe(f"{base}/+/availability")
                logger.info("Z2M: підключено до брокера %s:%s", config.MQTT_HOST, config.MQTT_PORT)
                async for message in client.messages:
                    _store(message.topic.value, message.payload)
        except Exception as exc:  # noqa: BLE001 — фонове завдання має жити
            logger.warning("Z2M: помилка підписки (%r); повтор через 5 с", exc)
        await asyncio.sleep(5)
