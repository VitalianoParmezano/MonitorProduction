"""Підключення до PostgreSQL через пули з'єднань (psycopg3, без ORM).

Два пули: основний (запис і читання) та окремий лише для читання
(readonly_user, для SQL-консолі й конструктора запитів).

З'єднання працюють в autocommit; багатоопераційні зміни обгортаються в
conn.transaction() на місці виклику. Дані в SQL підставляються лише параметрами.
"""
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

_pool: ConnectionPool | None = None
_readonly_pool: ConnectionPool | None = None


def _configure(conn) -> None:
    """Налаштування кожного нового з'єднання: dict-рядки та часовий пояс.

    PostgreSQL не дозволяє параметри-плейсхолдери в SET, тому літерал
    підставляємо через psycopg.sql.Literal (коректно екранує рядок).
    """
    conn.row_factory = dict_row
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("SET TIME ZONE {}").format(sql.Literal(config.APP_TIMEZONE))
        )


def _make_pool(host, port, dbname, user, password, max_size):
    return ConnectionPool(
        "",
        kwargs={
            "host": host,
            "port": port,
            "dbname": dbname,
            "user": user,
            "password": password,
            "autocommit": True,
        },
        min_size=1,
        max_size=max_size,
        configure=_configure,
    )


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = _make_pool(
            config.DB_HOST,
            config.DB_PORT,
            config.POSTGRES_DB,
            config.POSTGRES_USER,
            config.POSTGRES_PASSWORD,
            max_size=10,
        )
    return _pool


def get_readonly_pool() -> ConnectionPool:
    global _readonly_pool
    if _readonly_pool is None:
        _readonly_pool = _make_pool(
            config.DB_HOST,
            config.DB_PORT,
            config.POSTGRES_DB,
            config.READONLY_USER,
            config.READONLY_PASSWORD,
            max_size=5,
        )
    return _readonly_pool


def fetch_all(query: str, params=None):
    with get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)
            return cur.fetchall()


def fetch_one(query: str, params=None):
    with get_pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(query, params)
            return cur.fetchone()


def execute(query: str, params=None) -> int:
    with get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, params)
            return cur.rowcount
