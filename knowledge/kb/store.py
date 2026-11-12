"""Minimal typed knowledge store: versioned, redacted, audit-logged."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from knowledge.events import redact
from knowledge.kb.audit import _row_hash
from knowledge.kb.reader import KBItem, ReadResult, _compute_freshness

logger = logging.getLogger(__name__)

ALLOWED_ACTORS = {"tool", "orchestrator", "human"}
MAX_QUERY_TERMS = 8
QUERY_LIMIT = 10
CANDIDATE_LIMIT = 20

_COLUMNS = "kind, key, content, metadata, version, updated_at"


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _close(conn) -> None:
    try:
        conn.close()
    except Exception:
        pass


def _json_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str, ensure_ascii=False, sort_keys=True)


def _redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {str(k): _redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_obj(v) for v in value]
    return value


def _row_to_item(row: tuple) -> KBItem:
    kind, key, content, metadata, version, updated_at = row
    item = KBItem(
        kind=kind,
        key=key,
        content=redact(content),
        updated_at=updated_at,
        metadata=metadata or {},
        version=int(version or 1),
    )
    return _compute_freshness(item)


def _terms(query: str) -> list[str]:
    seen: list[str] = []
    for term in re.findall(r"[a-z0-9]{2,}", (query or "").lower()):
        if term not in seen:
            seen.append(term)
        if len(seen) >= MAX_QUERY_TERMS:
            break
    return seen


def _rank(rows: list[tuple], terms: list[str]) -> list[tuple]:
    def score(row: tuple) -> tuple:
        content = str(row[2] or "").lower()
        hits = sum(1 for term in terms if term in content)
        return (-hits, str(row[1]))

    return sorted(rows, key=score)


def read(
    key: str | None = None,
    query: str | None = None,
    kinds: list[str] | None = None,
    conn=None,
) -> ReadResult:
    """Exact read by key, or lexical search by query; never raises."""
    close_conn = False
    try:
        if conn is None:
            conn = _connect()
            close_conn = True
        with conn.cursor() as cur:
            if key is not None:
                if kinds:
                    cur.execute(
                        f"SELECT {_COLUMNS} FROM kb_items WHERE key = %s AND kind = ANY(%s) "
                        "ORDER BY kind, updated_at DESC",
                        (key, list(kinds)),
                    )
                else:
                    cur.execute(
                        f"SELECT {_COLUMNS} FROM kb_items WHERE key = %s ORDER BY kind, updated_at DESC",
                        (key,),
                    )
                rows = list(cur.fetchall())
            elif query and query.strip():
                terms = _terms(query)
                if not terms:
                    return ReadResult()
                clauses = ["content ILIKE %s" for _ in terms]
                params: list[Any] = [f"%{term}%" for term in terms]
                where = "(" + " OR ".join(clauses) + ")"
                if kinds:
                    where += " AND kind = ANY(%s)"
                    params.append(list(kinds))
                params.append(CANDIDATE_LIMIT)
                cur.execute(
                    f"SELECT {_COLUMNS} FROM kb_items WHERE {where} ORDER BY updated_at DESC LIMIT %s",
                    tuple(params),
                )
                rows = _rank(list(cur.fetchall()), terms)[:QUERY_LIMIT]
            else:
                return ReadResult()
        items = [_row_to_item(row) for row in rows]
        return ReadResult(items=items, found=bool(items))
    except Exception as exc:
        logger.warning("kb.read unavailable: %s", exc)
        return ReadResult()
    finally:
        if close_conn and conn is not None:
            _close(conn)


def _audit(cur, actor: str, action: str, kind: str, key: str, version: int | None, content_sha: str) -> None:
    cur.execute("SELECT row_hash FROM kb_audit ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    prev = str(row[0]) if row and row[0] else ""
    ts = datetime.now(timezone.utc)
    row_hash = _row_hash(
        prev,
        str(ts),
        actor,
        action,
        kind,
        key,
        "" if version is None else str(version),
        content_sha or "",
    )
    cur.execute(
        "INSERT INTO kb_audit (ts, actor, action, kind, key, version, content_sha, prev_hash, row_hash) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (ts, actor, action, kind, key, version, content_sha or "", prev, row_hash),
    )


def _audit_reject(kind: str, key: str, actor: str) -> bool:
    try:
        conn = _connect()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("kb_store",))
                    _audit(cur, actor, "reject", kind, key, None, "")
        finally:
            _close(conn)
    except Exception as exc:
        logger.warning("kb.write reject audit failed: %s", exc)
    return False


def write(
    kind: str,
    key: str,
    content: Any,
    metadata: dict[str, Any] | None = None,
    actor: str = "tool",
    conn=None,
) -> bool:
    """Upsert one versioned item; reject unknown actors; never raises."""
    if actor not in ALLOWED_ACTORS:
        logger.warning("kb.write rejected actor=%s kind=%s", actor, kind)
        return _audit_reject(str(kind or ""), str(key or ""), str(actor))
    if not isinstance(kind, str) or not kind.strip() or not isinstance(key, str) or not key.strip():
        logger.warning("kb.write rejected empty kind/key")
        return False

    close_conn = False
    try:
        text = redact(_json_text(content))
        meta_json = json.dumps(_redact_obj(metadata or {}), default=str, sort_keys=True)
        content_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if conn is None:
            conn = _connect()
            close_conn = True
        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("kb_store",))
                cur.execute(
                    "INSERT INTO kb_items (kind, key, content, metadata, version, updated_at) "
                    "VALUES (%s, %s, %s, %s::jsonb, 1, now()) "
                    "ON CONFLICT (kind, key) DO UPDATE SET content = EXCLUDED.content, "
                    "metadata = EXCLUDED.metadata, version = kb_items.version + 1, updated_at = now() "
                    "RETURNING version",
                    (kind.strip()[:200], key.strip()[:500], text, meta_json),
                )
                version = int(cur.fetchone()[0])
                _audit(cur, actor, "write", kind.strip(), key.strip(), version, content_sha)
        return True
    except Exception as exc:
        logger.warning("kb.write failed kind=%s key=%s: %s", kind, key, exc)
        return False
    finally:
        if close_conn and conn is not None:
            _close(conn)
