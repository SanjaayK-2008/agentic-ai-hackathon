"""Append-only session event log with redaction and truncation."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from knowledge import config

logger = logging.getLogger(__name__)

MAX_STRING_CHARS = 2000

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_SECRET_ASSIGN = re.compile(
    r"(?i)\b(api[_-]?key|password|passwd|secret)\b(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;}\]]+)"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")


def redact(text: str) -> str:
    """Strip private keys, credential assignments and bearer tokens."""
    text = _PRIVATE_KEY.sub("[REDACTED_PRIVATE_KEY]", text)
    text = _SECRET_ASSIGN.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    return _BEARER.sub("Bearer [REDACTED]", text)


def _sanitize(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value[:MAX_STRING_CHARS])
    if isinstance(value, dict):
        return {str(k): _sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v) for v in value]
    return value


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _insert(conn, session_id: str, event_type: str, body: str) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (session_id,))
        cur.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM session_events WHERE session_id = %s",
            (session_id,),
        )
        row = cur.fetchone()
        seq = int(row[0]) if row and row[0] is not None else 1
        cur.execute(
            "INSERT INTO session_events (session_id, seq, type, payload) "
            "VALUES (%s, %s, %s, %s)",
            (session_id, seq, event_type, body),
        )


def log_event(session_id: str, type: str, payload: Any) -> None:
    """Append one event; never raises and respects EVENTS_ENABLED."""
    if not config.EVENTS_ENABLED:
        return
    try:
        event_type = redact(str(type)[:MAX_STRING_CHARS])
        body = json.dumps(_sanitize(payload), default=str, ensure_ascii=False)
        for attempt in range(2):
            conn = None
            try:
                conn = _connect()
                with conn:
                    _insert(conn, session_id, event_type, body)
                return
            except Exception as exc:
                if attempt == 0 and getattr(exc, "sqlstate", None) == "23505":
                    continue
                logger.warning("log_event failed session=%s type=%s: %s", session_id, event_type, exc)
                return
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
    except Exception as exc:
        logger.warning("log_event failed session=%s: %s", session_id, exc)
