"""Initialize the database schema and run all migrations."""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from knowledge.db import init_db  # noqa: E402

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    try:
        init_db()
    except Exception as exc:
        logging.getLogger("knowledge.init_db").error("database initialization failed: %s", exc)
        raise SystemExit(1)
    logging.getLogger("knowledge.init_db").info("Database initialized successfully.")
