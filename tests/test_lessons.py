"""Offline tests for knowledge.lessons and kb actor validation."""
import json
from types import SimpleNamespace

import pytest

from knowledge import kb, lessons
from knowledge.kb import store as kb_store

TRACE_A = "TypeError: Cannot read /app/src/a.ts:10:5 'total'\n    at run (/app/src/a.ts:10:5)"
TRACE_B = "TypeError: Cannot read /srv/lib/b.ts:99:12 'other'\n    at run (/srv/lib/b.ts:99:12)"


class Item:
    def __init__(self, kind, key, content, metadata=None, version=1):
        self.kind = kind
        self.key = key
        self.content = content
        self.metadata = metadata or {}
        self.version = version

    def text(self):
        return self.content


class FakeKB:
    def __init__(self):
        self.rows = {}
        self.queries = []

    def read(self, key=None, query=None, kinds=None, conn=None):
        found = []
        for (kind, row_key), row in sorted(self.rows.items()):
            if kinds and kind not in kinds:
                continue
            if key is not None and row_key != key:
                continue
            if key is None:
                if not query:
                    continue
                if query.lower() not in row["content"].lower():
                    continue
                self.queries.append(query)
            found.append(Item(kind, row_key, row["content"], row["metadata"], row["version"]))
        return SimpleNamespace(items=found, found=bool(found))

    def write(self, kind, key, content, metadata=None, actor="tool"):
        if actor not in {"tool", "orchestrator", "human"}:
            return False
        self.rows[(kind, key)] = {
            "content": json.dumps(content),
            "metadata": metadata or {},
            "version": 1,
        }
        return True


@pytest.fixture
def fake_kb(monkeypatch):
    fake = FakeKB()
    monkeypatch.setattr(kb, "read", fake.read)
    monkeypatch.setattr(kb, "write", fake.write)
    return fake


def test_signature_stable_across_paths_and_lines():
    assert lessons.error_signature(TRACE_A) == lessons.error_signature(TRACE_B)


def test_different_errors_differ():
    other = "ValueError: bad input 'x'"
    assert lessons.error_signature(TRACE_A) != lessons.error_signature(other)


def test_empty_trace_has_no_signature():
    assert lessons.error_signature("") == ""
    assert lessons.lookup_lessons("") == []


def test_round_trip(fake_kb):
    assert lessons.record_lesson(TRACE_A, "guard the optional value", ["src/a.ts"], "s1")
    rows = lessons.lookup_lessons(TRACE_A)
    assert len(rows) == 1
    assert rows[0]["fix"] == "guard the optional value"
    assert rows[0]["files"] == ["src/a.ts"]
    assert rows[0]["times_seen"] == 1
    assert rows[0]["signature"] == lessons.error_signature(TRACE_A)


def test_times_seen_increments_and_newest_fix_wins(fake_kb):
    lessons.record_lesson(TRACE_A, "first fix", ["src/a.ts"], "s1")
    lessons.record_lesson(TRACE_A, "second fix", ["src/a.ts"], "s2")
    rows = lessons.lookup_lessons(TRACE_A)
    assert rows[0]["times_seen"] == 2
    assert rows[0]["fix"] == "second fix"


def test_fix_truncated_to_400_chars(fake_kb):
    lessons.record_lesson(TRACE_A, "f" * 600, [], "s1")
    assert len(lessons.lookup_lessons(TRACE_A)[0]["fix"]) == 400


def test_recording_never_raises_when_kb_fails(fake_kb, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(kb, "write", boom)
    assert lessons.record_lesson(TRACE_A, "fix", [], "s1") is False


def test_kb_write_rejects_llm_actor(monkeypatch):
    def offline():
        raise RuntimeError("offline")

    monkeypatch.setattr(kb_store, "_connect", offline)
    assert kb_store.write("lesson", "sig", {"fix": "x"}, actor="llm") is False
