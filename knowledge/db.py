import logging
import time
from pathlib import Path

import psycopg

try:
    from .config import DATABASE_URL
except ImportError:
    from config import DATABASE_URL

logger = logging.getLogger("knowledge.db")

_OFFLINE_UNTIL = 0.0
OFFLINE_BACKOFF_S = 10.0


def get_conn(conninfo: str | None = None, **kwargs) -> psycopg.Connection:
    """
    Establish and return a connection to the PostgreSQL database.
    Defaults to the DATABASE_URL configured in config.py.
    Fails fast with a short timeout and a brief circuit breaker so the
    knowledge layer degrades instead of hanging when the DB is down.
    """
    global _OFFLINE_UNTIL
    if time.monotonic() < _OFFLINE_UNTIL:
        raise psycopg.OperationalError("database unavailable after a recent connection failure")
    kwargs.setdefault("connect_timeout", 2)
    try:
        conn = psycopg.connect(conninfo or DATABASE_URL, **kwargs)
    except Exception:
        _OFFLINE_UNTIL = time.monotonic() + OFFLINE_BACKOFF_S
        raise
    _OFFLINE_UNTIL = 0.0
    return conn


def _migration_files() -> list[Path]:
    base = Path(__file__).resolve().parent
    files = [
        path
        for directory in (base / "migrations", base / "kb" / "migrations")
        if directory.is_dir()
        for path in directory.glob("*.sql")
    ]
    return sorted(files, key=lambda path: path.name)


def init_db(schema_path: Path | str | None = None) -> None:
    """
    Apply schema.sql and all numbered migrations. Safe to run multiple times (idempotent).
    """
    if schema_path is None:
        schema_path = Path(__file__).resolve().parent / "schema.sql"
    else:
        schema_path = Path(schema_path)

    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
            for migration in _migration_files():
                cur.execute(migration.read_text(encoding="utf-8"))
        conn.commit()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    init_db()
    logger.info("Database initialized successfully.")
