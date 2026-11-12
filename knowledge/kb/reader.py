from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from knowledge import config

logger = logging.getLogger(__name__)

STATUS_STALE_DAYS = 1


@dataclass
class KBItem:
    kind: str
    key: str
    content: str
    updated_at: datetime
    age_days: float = 0.0
    stale: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)
    version: int = 1

    def text(self) -> str:
        prefix = "[STALE] " if self.stale else ""
        return f"{prefix}{self.content}"


@dataclass
class ReadResult:
    items: List[KBItem] = field(default_factory=list)
    found: bool = False

    def context_string(self) -> str:
        return "\n\n".join(item.text() for item in self.items)


def _compute_freshness(item: KBItem) -> KBItem:
    now = datetime.now(timezone.utc)
    updated = item.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    age = (now - updated).total_seconds() / 86400.0
    item.age_days = round(age, 2)
    threshold = STATUS_STALE_DAYS if item.kind == "status" else config.KB_STALE_DAYS
    item.stale = item.age_days > threshold
    return item


def read(kind: str, key: str, conn=None) -> ReadResult:
    _conn = conn
    close_conn = False
    if _conn is None:
        try:
            from knowledge.db import get_conn

            _conn = get_conn()
            close_conn = True
        except Exception as exc:
            logger.error("kb.reader: cannot open DB connection: %s", exc)
            return ReadResult(items=[], found=False)

    try:
        with _conn.cursor() as cur:
            cur.execute(
                "SELECT kind, key, content, updated_at, metadata "
                "FROM kb_items WHERE kind = %s AND key = %s",
                (kind, key),
            )
            rows = cur.fetchall()
        if not rows:
            return ReadResult(items=[], found=False)

        items: List[KBItem] = []
        for row in rows:
            r_kind, r_key, r_content, r_updated_at, r_metadata = row
            item = KBItem(
                kind=r_kind,
                key=r_key,
                content=r_content,
                updated_at=r_updated_at,
                metadata=r_metadata or {},
            )
            _compute_freshness(item)
            items.append(item)
            logger.debug(
                "kb.reader: kind=%s key=%s age_days=%.1f stale=%s",
                item.kind,
                item.key,
                item.age_days,
                item.stale,
            )
        return ReadResult(items=items, found=True)
    except Exception as exc:
        logger.error("kb.reader: query failed: %s", exc)
        return ReadResult(items=[], found=False)
    finally:
        if close_conn and _conn:
            try:
                _conn.close()
            except Exception:
                pass
