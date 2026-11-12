"""Deterministic session replay from events and recorded outcomes."""
from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Any

from knowledge.router.outcomes import fetch_outcomes

logger = logging.getLogger("knowledge.replay")


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _payload(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return value
    return value


def _event_rows(session_id: str, limit: int) -> list[tuple]:
    conn = None
    try:
        conn = _connect()
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT seq, type, payload, ts FROM session_events "
                    "WHERE session_id = %s ORDER BY seq ASC LIMIT %s",
                    (session_id, limit),
                )
                return list(cur.fetchall())
    except Exception as exc:
        logger.warning("replay events query failed (%s)", exc)
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def replay_session(session_id: str, limit: int = 200) -> dict[str, Any]:
    """Rebuild a session timeline; never raises."""
    try:
        events = [
            {"seq": row[0], "type": row[1], "payload": _payload(row[2]), "ts": str(row[3])}
            for row in _event_rows(session_id, limit)
        ]
        decisions = fetch_outcomes(session_id=session_id, limit=limit)
        types = Counter(event["type"] for event in events)
        states = Counter(str(decision.get("final_state")) for decision in decisions)
        return {
            "session_id": session_id,
            "events": events,
            "decisions": decisions,
            "summary": {
                "event_count": len(events),
                "event_types": dict(sorted(types.items())),
                "decision_count": len(decisions),
                "final_states": dict(sorted(states.items())),
                "last_event": events[-1]["type"] if events else None,
            },
        }
    except Exception as exc:
        logger.warning("replay_session failed (%s)", exc)
        return {
            "session_id": session_id,
            "events": [],
            "decisions": [],
            "summary": {},
        }
