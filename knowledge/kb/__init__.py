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


def _state_query(state: Any) -> str | None:
    try:
        if isinstance(state, str):
            return state.strip() or None
        if not isinstance(state, dict):
            return None
        task = state.get("current_task") or state.get("currentTask") or state.get("task")
        if isinstance(task, str):
            return task.strip() or None
        if isinstance(task, dict):
            parts = [task.get("title"), task.get("description")]
            text = " ".join(str(part).strip() for part in parts if part)
            if text:
                return text
        prompt = state.get("original_prompt") or state.get("originalPrompt")
        return str(prompt).strip() or None if prompt else None
    except Exception:
        return None


def _task_query(task: Any) -> str | None:
    if isinstance(task, str):
        return task.strip() or None
    if isinstance(task, dict):
        parts = [task.get("title"), task.get("description")]
        text = " ".join(str(part).strip() for part in parts if part)
        return text or None
    return None


def read(
    key: str | None = None,
    query: str | None = None,
    kinds: list[str] | None = None,
    conn: Any = None,
    session_id: str = "kb",
    state: Any = None,
    task: Any = None,
):
    """Read items and log the access; never raises.

    ``state`` and ``task`` are optional conveniences: when no explicit query is
    supplied, a query is derived from the task text or the state's current task.
    """
    if query is None and key is None:
        query = _task_query(task) or _state_query(state)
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
