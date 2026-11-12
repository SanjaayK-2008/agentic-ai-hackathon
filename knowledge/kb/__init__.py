"""Typed knowledge store. Public surface is exactly read and write."""
from __future__ import annotations

from typing import Any

from knowledge.events import log_event
from knowledge.kb.store import read as _read
from knowledge.kb.store import write as _write

__all__ = ["read", "write"]


def _log(op: str, ok: bool, session_id: str, payload: dict[str, Any]) -> None:
    try:
        log_event(session_id or "kb", op, {"ok": bool(ok), **payload})
    except Exception:
        pass


def read(
    key: str | None = None,
    query: str | None = None,
    kinds: list[str] | None = None,
    conn: Any = None,
    session_id: str = "kb",
):
    """Read items and log the access; never raises."""
    result = _read(key=key, query=query, kinds=kinds, conn=conn)
    _log(
        "kb_read",
        bool(getattr(result, "found", False)),
        session_id,
        {"key": key, "query": query, "kinds": kinds},
    )
    return result


def write(
    kind: str,
    key: str,
    content: Any,
    metadata: dict[str, Any] | None = None,
    actor: str = "tool",
    conn: Any = None,
    session_id: str = "kb",
) -> bool:
    """Write an item and log the access; never raises."""
    ok = _write(kind=kind, key=key, content=content, metadata=metadata, actor=actor, conn=conn)
    _log("kb_write", ok, session_id, {"kind": kind, "key": key, "actor": actor})
    return ok
