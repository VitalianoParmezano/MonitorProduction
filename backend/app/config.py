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

# Ліміти розміру файлів; мають збігатися з client_max_body_size у Nginx.
MAX_PHOTO_SIZE = 10 * 1024 * 1024      # 10 МБ
MAX_DATASHEET_SIZE = 30 * 1024 * 1024  # 30 МБ

# SQL-консоль (лише для читання)
SQL_TIMEOUT = "3s"
SQL_MAX_ROWS = 500


def ensure_dirs() -> None:
    """Створити директорії для завантажених файлів, якщо їх немає."""
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    os.makedirs(DATASHEETS_DIR, exist_ok=True)
