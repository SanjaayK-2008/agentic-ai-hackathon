from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from knowledge.kb.reader import KBItem, ReadResult, _compute_freshness, read


def _make_item(kind: str, days_old: float) -> KBItem:
    updated_at = datetime.now(timezone.utc) - timedelta(days=days_old)
    item = KBItem(kind=kind, key="test-key", content="some content", updated_at=updated_at)
    _compute_freshness(item)
    return item


def test_stale_flag_set_for_old_item():
    item = _make_item(kind="doc", days_old=20)
    assert item.stale is True
    assert "[STALE]" in item.text()


def test_stale_flag_not_set_for_recent_item():
    item = _make_item(kind="doc", days_old=1)
    assert item.stale is False
    assert "[STALE]" not in item.text()


def test_stale_flag_status_kind_stale_after_one_day():
    item = _make_item(kind="status", days_old=2)
    assert item.stale is True
    assert "[STALE]" in item.text()


def test_stale_flag_status_kind_fresh_within_one_day():
    item = _make_item(kind="status", days_old=0.5)
    assert item.stale is False


def test_read_returns_found_false_on_db_error():
    result = read(kind="doc", key="missing", conn=None)
    assert result.found is False
    assert result.items == []


def test_read_uses_provided_conn():
    mock_conn = MagicMock()
    mock_cursor = MagicMock()
    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)
    updated_at = datetime.now(timezone.utc) - timedelta(days=5)
    mock_cursor.fetchall.return_value = [
        ("doc", "k1", "hello world", updated_at, {})
    ]
    result = read(kind="doc", key="k1", conn=mock_conn)
    assert result.found is True
    assert len(result.items) == 1
    assert result.items[0].stale is False
    assert "[STALE]" not in result.items[0].text()
