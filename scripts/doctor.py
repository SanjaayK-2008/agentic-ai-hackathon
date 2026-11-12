"""Environment diagnostics for the knowledge layer. Never raises."""
import argparse
import importlib.util
import logging
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

log = logging.getLogger("doctor")
RESULTS = []
OPTIONAL_PACKAGES = ["sentence_transformers", "sklearn", "joblib", "numpy", "fastapi", "uvicorn", "pytest"]
REQUIRED_PACKAGES = ["psycopg", "pydantic"]
TABLES = ["chunks", "file_sha", "kb_items", "kb_symbols", "guard_events", "dlq_packets", "route_outcomes", "session_events"]


def _record(status: str, name: str, detail: str = "") -> None:
    RESULTS.append((status, name, detail))
    log.info("%s %s%s", status, name, f" - {detail}" if detail else "")


def _safe(name, fn, level="FAIL"):
    try:
        fn()
    except Exception as exc:
        _record(level, name, f"{exc.__class__.__name__}: {exc}")


def check_python() -> None:
    version = sys.version_info
    assert version >= (3, 11), f"python {version.major}.{version.minor} < 3.11"
    _record("OK", "python", f"{platform.python_version()} on {platform.platform()}")


def check_packages() -> None:
    for module in REQUIRED_PACKAGES:
        assert importlib.util.find_spec(module), f"{module} not installed"
        _record("OK", f"package {module}")
    for module in OPTIONAL_PACKAGES:
        if importlib.util.find_spec(module):
            _record("OK", f"package {module}")
        else:
            _record("WARN", f"package {module}", "optional dependency missing")


def check_files() -> None:
    files = {
        "requirements": ROOT / "knowledge" / "requirements.txt",
        "prompt rules": ROOT / "knowledge" / "prompts" / "system_rules.txt",
        "migration 004": ROOT / "knowledge" / "migrations" / "004_innovations.sql",
        "migration 005": ROOT / "knowledge" / "migrations" / "005_kb_items.sql",
        "api contract": ROOT / "docs" / "knowledge_api_contract.md",
    }
    missing = [label for label, path in files.items() if not path.is_file()]
    assert not missing, f"missing: {', '.join(missing)}"
    _record("OK", "project files", f"{len(files)} present")


def check_config() -> None:
    from knowledge import config

    assert config.SMALL_MODEL and config.LARGE_MODEL, "model ids empty"
    assert config.SESSION_BUDGET_USD > 0, "budget must be positive"
    _record(
        "OK",
        "config",
        f"small={config.SMALL_MODEL} large={config.LARGE_MODEL} budget=${config.SESSION_BUDGET_USD} "
        f"events={'on' if config.EVENTS_ENABLED else 'off'} slack={'set' if config.SLACK_WEBHOOK_URL else 'unset'}",
    )


def check_router_assets() -> None:
    from knowledge.router.router import DEFAULT_MODEL_PATH

    metrics = DEFAULT_MODEL_PATH.parent / "metrics.json"
    status = "OK" if DEFAULT_MODEL_PATH.is_file() else "WARN"
    _record(status, "router model", f"{DEFAULT_MODEL_PATH.name} {'present' if DEFAULT_MODEL_PATH.is_file() else 'absent (heuristic fallback)'}")
    _record("OK" if metrics.is_file() else "WARN", "router metrics", metrics.name)


def check_database() -> None:
    from knowledge.db import get_conn

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            row = cur.fetchone()
            _record("OK", "database", str(row[0]).split(",")[0] if row else "connected")
            cur.execute("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            _record("OK" if cur.fetchone() else "FAIL", "pgvector extension")
            cur.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
            )
            present = {row[0] for row in cur.fetchall()}
    missing = [table for table in TABLES if table not in present]
    if missing:
        _record("WARN", "tables", f"missing: {', '.join(missing)} (run python -m knowledge.db)")
    else:
        _record("OK", "tables", f"{len(TABLES)} present")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(description="Diagnose the knowledge layer environment.")
    parser.add_argument("--strict", action="store_true", help="exit 1 when a check fails")
    parser.add_argument("--offline", action="store_true", help="skip the database check")
    args = parser.parse_args()

    _safe("python", check_python)
    _safe("packages", check_packages)
    _safe("files", check_files)
    _safe("config", check_config)
    _safe("router assets", check_router_assets, level="WARN")
    if args.offline:
        _record("SKIP", "database", "--offline")
    else:
        _safe("database", check_database, level="WARN")

    fails = sum(1 for status, _, _ in RESULTS if status == "FAIL")
    warns = sum(1 for status, _, _ in RESULTS if status == "WARN")
    log.info("summary: %d checks, %d failed, %d warnings", len(RESULTS), fails, warns)
    return 1 if args.strict and fails else 0


if __name__ == "__main__":
    sys.exit(main())
