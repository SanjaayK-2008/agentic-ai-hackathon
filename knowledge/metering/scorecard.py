"""Per-session scorecard: cost, routing quality and guard health."""
from __future__ import annotations

import logging
from typing import Any

from knowledge.metering.budget import check_budget
from knowledge.metering.tracker import usage_summary
from knowledge.router.outcomes import fetch_outcomes, outcome_stats

logger = logging.getLogger("knowledge.scorecard")


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _scalar(sql: str, params: tuple[Any, ...]) -> int:
    conn = None
    try:
        conn = _connect()
        with conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
                return int(row[0]) if row and row[0] is not None else 0
    except Exception as exc:
        logger.warning("scorecard query failed (%s)", exc)
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _grade(score: float) -> str:
    if score >= 85:
        return "A"
    if score >= 70:
        return "B"
    if score >= 55:
        return "C"
    return "D"


def _score(saved_pct: float, pass_rate: float, block_rate: float) -> float:
    raw = 0.4 * saved_pct + 0.4 * (pass_rate * 100.0) + 0.2 * (1.0 - block_rate) * 100.0
    return round(min(100.0, max(0.0, raw)), 2)


def build_scorecard(session_id: str) -> dict[str, Any]:
    """Aggregate a session scorecard; never raises."""
    try:
        summary = usage_summary(session_id)
        budget = check_budget(session_id)
        routing = outcome_stats(fetch_outcomes(session_id=session_id, limit=1000))
        guard_events = _scalar("SELECT COUNT(*) FROM guard_events WHERE session_id = %s", (session_id,))
        guard_blocked = _scalar(
            "SELECT COUNT(*) FROM guard_events WHERE session_id = %s AND ok = false",
            (session_id,),
        )
        escalations = _scalar("SELECT COUNT(*) FROM dlq_packets WHERE session_id = %s", (session_id,))
        block_rate = round(guard_blocked / guard_events, 4) if guard_events else 0.0
        saved_pct = float(summary.get("saved_pct") or 0.0)
        score = _score(saved_pct, float(routing.get("pass_rate") or 0.0), block_rate)
        return {
            "session_id": session_id,
            "grade": _grade(score),
            "score": score,
            "cost": {
                "total_usd": summary.get("total_usd", 0.0),
                "baseline_all_large_usd": summary.get("baseline_all_large_usd", 0.0),
                "saved_usd": summary.get("saved_usd", 0.0),
                "saved_pct": saved_pct,
                "budget_state": budget.state,
                "remaining_usd": budget.remaining_usd,
            },
            "routing": {**routing, "escalations": escalations},
            "guards": {
                "events": guard_events,
                "blocked": guard_blocked,
                "block_rate": block_rate,
            },
            "alerts": summary.get("alerts", []),
        }
    except Exception as exc:
        logger.warning("build_scorecard failed (%s)", exc)
        return {
            "session_id": session_id,
            "grade": "D",
            "score": 0.0,
            "cost": {
                "total_usd": 0.0,
                "baseline_all_large_usd": 0.0,
                "saved_usd": 0.0,
                "saved_pct": 0.0,
                "budget_state": "ok",
                "remaining_usd": 0.0,
            },
            "routing": outcome_stats([]),
            "guards": {"events": 0, "blocked": 0, "block_rate": 0.0},
            "alerts": [],
        }
