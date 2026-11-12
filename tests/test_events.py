"""Offline tests for knowledge.events.log_event."""
import json

import pytest

from knowledge import events


class _Conflict(Exception):
    sqlstate = "23505"


class FakeDB:
    def __init__(self):
        self.seq = {}
        self.rows = []
        self.fail_inserts = 0
        self.connect_error = None

    def connect(self):
        if self.connect_error:
            raise RuntimeError(self.connect_error)
        return FakeConn(self)


class FakeCursor:
    def __init__(self, db):
        self.db = db
        self._result = None

    def execute(self, sql, params=None):
        if "MAX(seq)" in sql:
            session_id = params[0]
            self._result = (self.db.seq.get(session_id, 0) + 1,)
        elif "INSERT INTO session_events" in sql:
            if self.db.fail_inserts:
                self.db.fail_inserts -= 1
                raise _Conflict("duplicate seq")
            session_id, seq, event_type, body = params
            self.db.seq[session_id] = seq
            self.db.rows.append((session_id, seq, event_type, body))

    def fetchone(self):
        return self._result

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConn:
    def __init__(self, db):
        self.db = db

    def cursor(self):
        return FakeCursor(self.db)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(events, "_connect", fake.connect)
    return fake


def test_seq_increments_per_session(db):
    events.log_event("s1", "read", {"n": 1})
    events.log_event("s1", "read", {"n": 2})
    events.log_event("s2", "read", {})
    assert [(row[0], row[1]) for row in db.rows] == [("s1", 1), ("s1", 2), ("s2", 1)]


def test_strings_truncated_to_2000(db):
    events.log_event("s1", "read", {"blob": "x" * 2500})
    body = json.loads(db.rows[0][3])
    assert len(body["blob"]) == 2000


def test_secrets_redacted(db):
    events.log_event(
        "s1",
        "usage",
        {
            "note": "api_key=sekret123",
            "pem": "-----BEGIN PRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----",
            "auth": "Bearer abc.def-123",
        },
    )
    body = db.rows[0][3]
    assert "sekret123" not in body
    assert "MIIabc" not in body
    assert "abc.def-123" not in body
    assert "[REDACTED]" in body


def test_unique_conflict_retried_once(db):
    db.fail_inserts = 1
    events.log_event("s1", "read", {"n": 1})
    assert db.rows == [("s1", 1, "read", '{"n": 1}')]


def test_db_failure_does_not_raise(db):
    db.connect_error = "database is down"
    assert events.log_event("s1", "read", {"n": 1}) is None


def test_disabled_events_write_nothing(db, monkeypatch):
    monkeypatch.setattr(events.config, "EVENTS_ENABLED", False)
    events.log_event("s1", "read", {"n": 1})
    assert db.rows == []
