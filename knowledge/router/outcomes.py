"""Route outcomes: record final results and derive labels for retraining."""
from __future__ import annotations

import logging
from typing import Any

from knowledge.config import LARGE_MODEL

logger = logging.getLogger("knowledge.outcomes")

FINAL_STATES = {"pass", "fail", "escalated"}
_COLUMNS = (
    "session_id, ticket_id, node, task_text, model, p_hard, threshold, "
    "model_hash, retries, final_state, cost_usd, ts"
)


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _fetchall(sql: str, params: tuple[Any, ...]) -> list[tuple]:
    conn = _connect()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return list(cur.fetchall())
    finally:
        try:
            conn.close()
        except Exception:
            pass


def record_outcome(
    session_id: str,
    node: str,
    task_text: str,
    model: str,
    p_hard: float,
    final_state: str,
    *,
    ticket_id: str = "",
    threshold: float = 0.5,
    model_hash: str = "",
    retries: int = 0,
    cost_usd: float = 0.0,
) -> bool:
    """Store one routing outcome; never raises."""
    if final_state not in FINAL_STATES:
        logger.warning("record_outcome rejected final_state=%s", final_state)
        return False
    try:
        conn = _connect()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO route_outcomes (session_id, ticket_id, node, task_text, model, "
                        "p_hard, threshold, model_hash, retries, final_state, cost_usd) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (
                            session_id,
                            ticket_id,
                            node,
                            str(task_text)[:2000],
                            model,
                            float(p_hard),
                            float(threshold),
                            model_hash,
                            int(retries),
                            final_state,
                            float(cost_usd),
                        ),
                    )
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return True
    except Exception as exc:
        logger.warning("record_outcome failed (%s)", exc)
        return False


def fetch_outcomes(session_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    """Read outcomes newest first; never raises."""
    try:
        sql = f"SELECT {_COLUMNS} FROM route_outcomes"
        params: tuple[Any, ...]
        if session_id:
            sql += " WHERE session_id = %s"
            params = (session_id, limit)
        else:
            params = (limit,)
        sql += " ORDER BY ts DESC LIMIT %s"
        rows = _fetchall(sql, params)
        keys = [column.strip() for column in _COLUMNS.split(",")]
        return [dict(zip(keys, row)) for row in rows]
    except Exception as exc:
        logger.warning("fetch_outcomes failed (%s)", exc)
        return []


def label_outcome(row: dict[str, Any]) -> str:
    """Deterministic difficulty label: hard unless the small model passed."""
    if row.get("final_state") != "pass":
        return "hard"
    return "hard" if row.get("model") == LARGE_MODEL else "easy"


def outcome_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate pass rates and model split; never raises."""
    total = len(rows or [])
    if total == 0:
        return {
            "decisions": 0,
            "pass_rate": 0.0,
            "small_share": 0.0,
            "escalated": 0,
            "pass_rate_small": 0.0,
            "pass_rate_large": 0.0,
            "hard_share": 0.0,
        }
    small = [row for row in rows if row.get("model") != LARGE_MODEL]
    large = [row for row in rows if row.get("model") == LARGE_MODEL]
    passed = [row for row in rows if row.get("final_state") == "pass"]

    def _rate(group: list[dict[str, Any]]) -> float:
        if not group:
            return 0.0
        hits = sum(1 for row in group if row.get("final_state") == "pass")
        return round(hits / len(group), 4)

    return {
        "decisions": total,
        "pass_rate": round(len(passed) / total, 4),
        "small_share": round(len(small) / total, 4),
        "escalated": sum(1 for row in rows if row.get("final_state") == "escalated"),
        "pass_rate_small": _rate(small),
        "pass_rate_large": _rate(large),
        "hard_share": round(sum(1 for row in rows if label_outcome(row) == "hard") / total, 4),
    }
