"""End-to-end smoke: DB (optional), ingest, final checks and the test suite."""
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

log = logging.getLogger("smoke")


def _env() -> dict[str, str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{ROOT}{os.pathsep}{existing}" if existing else str(ROOT)
    return env


def run_step(name: str, cmd: list[str], timeout: int = 600) -> bool:
    log.info("==> %s", name)
    try:
        proc = subprocess.run(
            cmd,
            cwd=ROOT,
            env=_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        log.error("FAIL %s (timeout after %ss)", name, timeout)
        return False
    except Exception as exc:
        log.error("FAIL %s (%s)", name, exc)
        return False
    if proc.returncode != 0:
        for line in (proc.stdout or "").splitlines()[-25:]:
            log.error(line)
        log.error("FAIL %s (exit %s)", name, proc.returncode)
        return False
    log.info("OK   %s", name)
    return True


def db_available() -> bool:
    try:
        from knowledge.db import get_conn

        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        log.info("OK   database reachable")
        return True
    except Exception as exc:
        log.warning("SKIP database offline (%s) - running offline checks", exc.__class__.__name__)
        return False


def print_status() -> None:
    files = [
        ROOT / "knowledge" / "eval" / "results.json",
        ROOT / "knowledge" / "router" / "metrics.json",
        ROOT / "knowledge" / "router" / "eval.json",
    ]
    status_lines: list[str] = []
    for file_path in files:
        if not file_path.is_file():
            continue
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key, value in data.items():
                    rendered = json.dumps(value) if isinstance(value, (dict, list)) else str(value)
                    status_lines.append(f"{file_path.name} {key}: {rendered}")
            elif isinstance(data, list):
                for item in data:
                    status_lines.append(f"{file_path.name}: {json.dumps(item)}")
            else:
                status_lines.append(f"{file_path.name}: {data}")
        except Exception as exc:
            status_lines.append(f"{file_path.name}: {exc}")
    for line in status_lines[:10]:
        log.info(line)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    python = sys.executable
    ok = True

    if db_available():
        ok = run_step("init_db", [python, str(ROOT / "scripts" / "init_db.py")]) and ok
        ok = run_step(
            "ingest",
            [python, "-m", "knowledge.ingest", "--path", "knowledge/corpus", "--index"],
        ) and ok
    else:
        log.warning("SKIP init_db/ingest (offline mode)")

    ok = run_step("final_check", [python, str(ROOT / "scripts" / "final_check.py")]) and ok
    if (ROOT / "tests").is_dir():
        ok = run_step("pytest", [python, "-m", "pytest", "-q"]) and ok

    print_status()
    log.info("smoke %s", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
