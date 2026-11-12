"""Offline tests for deterministic session replay."""
from knowledge import replay


class FakeCursor:
    def __init__(self, log, rows):
        self.log = log
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        self.log.append((sql, params))

    def fetchall(self):
        return list(self.rows)


class FakeConn:
    def __init__(self, log, rows):
        self.log = log
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return FakeCursor(self.log, self.rows)

    def close(self):
        pass


def test_replay_builds_timeline_and_summary(monkeypatch):
    log = []
    rows = [
        (1, "route", '{"model": "small"}', "2026-11-12T00:00:01"),
        (2, "guard", {"guard": "symbols", "ok": False}, "2026-11-12T00:00:02"),
        (3, "guard", '{"guard": "symbols", "ok": true}', "2026-11-12T00:00:03"),
    ]
    monkeypatch.setattr(replay, "_connect", lambda: FakeConn(log, rows))
    monkeypatch.setattr(
        replay,
        "fetch_outcomes",
        lambda session_id=None, limit=500: [
            {"final_state": "pass", "model": "small"},
            {"final_state": "escalated", "model": "large"},
        ],
    )

    result = replay.replay_session("s1")

    assert [event["seq"] for event in result["events"]] == [1, 2, 3]
    assert result["events"][0]["payload"] == {"model": "small"}
    assert result["events"][1]["payload"]["ok"] is False
    assert result["summary"]["event_count"] == 3
    assert result["summary"]["event_types"] == {"guard": 2, "route": 1}
    assert result["summary"]["final_states"] == {"escalated": 1, "pass": 1}
    assert result["summary"]["last_event"] == "guard"
    sql, params = log[0]
    assert "ORDER BY seq ASC" in sql
    assert params == ("s1", 200)


def test_replay_preserves_query_order_and_limit(monkeypatch):
    log = []
    monkeypatch.setattr(replay, "_connect", lambda: FakeConn(log, []))
    monkeypatch.setattr(replay, "fetch_outcomes", lambda **kwargs: [])
    result = replay.replay_session("s2", limit=5)
    assert result["events"] == []
    assert log[0][1] == ("s2", 5)


def test_replay_never_raises_on_db_failure(monkeypatch):
    def offline():
        raise RuntimeError("database down")

    monkeypatch.setattr(replay, "_connect", offline)
    monkeypatch.setattr(replay, "fetch_outcomes", lambda **kwargs: [])
    result = replay.replay_session("s3")
    assert result["events"] == []
    assert result["decisions"] == []
    assert result["summary"]["event_count"] == 0


def test_replay_never_raises_on_bad_outcomes(monkeypatch):
    monkeypatch.setattr(replay, "_connect", lambda: FakeConn([], []))
    monkeypatch.setattr(replay, "fetch_outcomes", lambda **kwargs: 1 / 0)
    result = replay.replay_session("s4")
    assert result["summary"] == {}
