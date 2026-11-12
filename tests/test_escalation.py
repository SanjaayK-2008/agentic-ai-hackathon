"""Offline tests for escalation packets, persistence and notification."""
import json
from datetime import datetime, timezone

import pytest

from knowledge import escalation
from knowledge.escalation import (
    MAX_PACKET_BYTES,
    NEXT_STEPS,
    build_packet,
    list_packets,
    notify,
    save_packet,
    to_slack_payload,
)
from knowledge.state import NodeView

REQUIRED = {
    "packet_id",
    "ticket_id",
    "session_id",
    "reason",
    "graph_status",
    "retry_count",
    "last_exit_code",
    "error_signature",
    "pruned_error_tail",
    "files_touched",
    "cost",
    "retrieved_sources",
    "lessons_tried",
    "suggested_next_steps",
    "created_at",
}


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
    def __init__(self, log=None, rows=None):
        self.log = log if log is not None else []
        self.rows = rows or []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def cursor(self):
        return FakeCursor(self.log, self.rows)

    def close(self):
        pass


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(
        escalation, "check_budget", lambda sid: type("B", (), {"spent_usd": 1.0, "limit_usd": 10.0})()
    )
    monkeypatch.setattr(escalation, "cost_by_node", lambda sid: {"developer": 1.0})
    monkeypatch.setattr(escalation.kb, "read", lambda **kwargs: type("R", (), {"items": []})())
    monkeypatch.setattr(escalation.kb, "write", lambda *args, **kwargs: True)
    monkeypatch.setattr(escalation, "lookup_lessons", lambda trace: [])
    monkeypatch.setattr(escalation, "log_event", lambda *args, **kwargs: None)


def _view(trace="", retry=3):
    return NodeView(
        session_id="s1",
        ticket_id="T-1",
        task_title="fix build",
        task_description="repair the failing module",
        target_files=["src/app.ts"],
        retry_count=retry,
        compiler_error_trace=trace,
        last_exit_code=1,
        graph_status="BLOCKED",
    )


def test_packet_has_required_keys():
    packet = build_packet(_view("Error: boom"), "retries_exhausted", "s1")
    assert REQUIRED.issubset(packet)
    assert packet["reason"] == "retries_exhausted"
    assert packet["retry_count"] == 3
    assert packet["graph_status"] == "BLOCKED"


def test_packet_size_is_bounded():
    trace = "\n".join("A" * 1000 for _ in range(60))
    packet = build_packet(_view(trace), "repeated_failure", "s1")
    size = len(json.dumps(packet, default=str, ensure_ascii=False).encode("utf-8"))
    assert size < MAX_PACKET_BYTES


def test_packet_redacts_secrets():
    trace = (
        "Traceback\n"
        "api_key=SUPERSECRETVALUE\n"
        "password=hunter2\n"
        "Authorization: Bearer TOKEN123ABC\n"
        "-----BEGIN PRIVATE KEY-----\nMIIEsecretbody\n-----END PRIVATE KEY-----\n"
    )
    text = json.dumps(build_packet(_view(trace), "guard_blocked", "s1"), default=str)
    assert "SUPERSECRETVALUE" not in text
    assert "hunter2" not in text
    assert "TOKEN123ABC" not in text
    assert "MIIEsecretbody" not in text


def test_save_packet_and_list_back(monkeypatch):
    log = []
    monkeypatch.setattr(escalation, "_connect", lambda: FakeConn(log))
    packet = build_packet(_view("Error: boom"), "retries_exhausted", "s1")

    assert save_packet(packet) is True
    inserts = [params for sql, params in log if "INSERT INTO dlq_packets" in sql]
    assert inserts and inserts[0][0] == packet["packet_id"]

    now = datetime.now(timezone.utc)
    rows = [(packet["packet_id"], "T-1", "retries_exhausted", False, now, {"packet_id": packet["packet_id"]})]
    monkeypatch.setattr(escalation, "_connect", lambda: FakeConn(rows=rows))
    listed = list_packets("s1")
    assert listed[0]["packet_id"] == packet["packet_id"]
    assert listed[0]["reason"] == "retries_exhausted"


def test_notify_is_noop_without_webhook(monkeypatch):
    calls = []
    monkeypatch.setattr(escalation.config, "SLACK_WEBHOOK_URL", "")
    monkeypatch.setattr(escalation.urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    packet = build_packet(_view("Error: boom"), "retries_exhausted", "s1")
    assert notify(packet, send=True) is False
    assert calls == []


def test_notify_network_failure_does_not_raise(monkeypatch):
    attempts = []
    monkeypatch.setattr(escalation.config, "SLACK_WEBHOOK_URL", "https://hooks.example.invalid/x")

    def boom(*args, **kwargs):
        attempts.append(args)
        raise OSError("network down")

    monkeypatch.setattr(escalation.urllib.request, "urlopen", boom)
    packet = build_packet(_view("Error: boom"), "budget_exceeded", "s1")
    assert notify(packet, send=True) is False
    assert len(attempts) == 2


def test_next_steps_differ_per_reason():
    seen = set()
    for reason in NEXT_STEPS:
        steps = build_packet(_view("Error: boom"), reason, "s1")["suggested_next_steps"]
        assert len(steps) == 3
        assert tuple(steps) not in seen
        seen.add(tuple(steps))
    unknown = build_packet(_view("Error: boom"), "not_a_reason", "s1")
    assert unknown["reason"] == "repeated_failure"


def test_slack_payload_shape():
    packet = build_packet(_view("Error: boom"), "retries_exhausted", "s1")
    payload = to_slack_payload(packet)
    assert payload["blocks"][0]["type"] == "header"
    assert packet["ticket_id"] in payload["text"]
