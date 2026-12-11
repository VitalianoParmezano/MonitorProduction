"""Конфігурація застосунку: шляхи, ліміти файлів, таймаут запитів."""
import os

APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Europe/Kyiv")

# Підключення до БД (основний пул: запис і читання)
DB_HOST = os.environ.get("DB_HOST", "db")
DB_PORT = int(os.environ.get("DB_PORT", "5432"))
POSTGRES_DB = os.environ.get("POSTGRES_DB", "monitor")
POSTGRES_USER = os.environ.get("POSTGRES_USER", "monitor")
POSTGRES_PASSWORD = os.environ.get("POSTGRES_PASSWORD", "monitor")

# Окремий пул лише для читання (SQL-консоль, конструктор запитів)
READONLY_USER = os.environ.get("READONLY_USER", "readonly_user")
READONLY_PASSWORD = os.environ.get("READONLY_PASSWORD", "")

# Адмінка (HTTP Basic)
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin")

# Файли (uploads)
UPLOADS_DIR = os.environ.get("UPLOADS_DIR", "/app/uploads")
PHOTOS_DIR = os.path.join(UPLOADS_DIR, "photos")
DATASHEETS_DIR = os.path.join(UPLOADS_DIR, "datasheets")
INSTRUCTIONS_DIR = os.path.join(UPLOADS_DIR, "instructions")

# Ліміти розміру файлів; мають збігатися з client_max_body_size у Nginx.
MAX_PHOTO_SIZE = 10 * 1024 * 1024      # 10 МБ
MAX_DATASHEET_SIZE = 30 * 1024 * 1024  # 30 МБ
MAX_INSTRUCTION_SIZE = 30 * 1024 * 1024  # 30 МБ

# SQL-консоль (лише для читання)
SQL_TIMEOUT = "3s"
SQL_MAX_ROWS = 500

# Zigbee2MQTT / MQTT (розділ 11 README): підписник у backend/app/z2m.py.
# Типові значення працюють усередині Docker (сервіс mosquitto резолвиться за ім'ям).
MQTT_HOST = os.environ.get("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
MQTT_USER = os.environ.get("MQTT_USER", "")
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD", "")
MQTT_BASE_TOPIC = os.environ.get("MQTT_BASE_TOPIC", "zigbee2mqtt")
MQTT_ENABLED = os.environ.get("MQTT_ENABLED", "1") == "1"
# Вибір пристроїв, коли в мережі кілька Zigbee-пристроїв (розділ 11 README).
# Кожна змінна — модель пристрою для своєї групи показників (z2m.SENSOR_GROUPS):
# підрядок без регістру в model/model_id із basic cluster (Z2M віддає їх у
# zigbee2mqtt/bridge/devices) або в полі model самого стану.
# Порожньо = перший пристрій, що віддає потрібні поля групи.
# Friendly name для вибору не використовується — це лише назва в логах та API.
Z2M_METER_MODEL = os.environ.get("Z2M_METER_MODEL", "")    # напруга/струм (характеристики 5, 6)
Z2M_GROUND_MODEL = os.environ.get("Z2M_GROUND_MODEL", "")  # опір заземлення (характеристика 3)
Z2M_STALE_SECONDS = int(os.environ.get("Z2M_STALE_SECONDS", "60"))


def ensure_dirs() -> None:
    """Створити директорії для завантажених файлів, якщо їх немає."""
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    os.makedirs(DATASHEETS_DIR, exist_ok=True)
    os.makedirs(INSTRUCTIONS_DIR, exist_ok=True)
