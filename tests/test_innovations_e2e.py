"""Offline end-to-end coverage across all innovations (I0-I10, X1)."""
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from knowledge import kb, replay
from knowledge.adapter import build_node_inputs
from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.contracts import BudgetStatus, RouteDecision
from knowledge.escalation import build_packet, notify, save_packet, to_slack_payload
from knowledge.guards import symbols
from knowledge.guards.symbols import check_symbols
from knowledge.lessons import error_signature, lookup_lessons, record_lesson
from knowledge.metering import scorecard
from knowledge.prompt_compiler import compile_prompt
from knowledge.router import outcomes
from knowledge.router.outcomes import fetch_outcomes, record_outcome
from knowledge.router.retrain import retrain
from knowledge.state import validate_state

SESSION = "11111111-1111-1111-1111-111111111111"
TASK_ID = "22222222-2222-2222-2222-222222222222"
TRACE = "TypeError: Cannot read /app/src/a.ts:10:5 'total'\n    at run (/app/src/a.ts:10:5)"


class FakeKB:
    def __init__(self):
        self.rows = {}

    def read(self, key=None, query=None, kinds=None, conn=None, session_id="kb"):
        found = []
        for (kind, row_key), value in sorted(self.rows.items()):
            if kinds and kind not in kinds:
                continue
            if key is not None and row_key != key:
                continue
            if key is None and (not query or query.lower() not in value["content"].lower()):
                continue
            found.append(
                SimpleNamespace(
                    kind=kind, key=row_key, content=value["content"],
                    metadata=value["metadata"], version=1,
                )
            )
        return SimpleNamespace(items=found, found=bool(found))

    def write(self, kind, key, content, metadata=None, actor="tool", conn=None, session_id="kb"):
        if actor not in {"tool", "orchestrator", "human"}:
            return False
        self.rows[(kind, key)] = {"content": json.dumps(content), "metadata": metadata or {}}
        return True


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

    def fetchone(self):
        return (1,) if self.rows else None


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


def _state(retry=2):
    return {
        "ticketId": "T-100",
        "sessionId": SESSION,
        "originalPrompt": "add refunds",
        "workspaceDir": "/tmp/ws",
        "retryCount": retry,
        "graphStatus": "CODING",
        "lastExitCode": 1,
        "compilerErrorTrace": TRACE,
        "currentTask": {
            "id": TASK_ID,
            "title": "Add refunds",
            "description": "refund flow",
            "targetFiles": ["src/refunds.ts"],
        },
    }


@pytest.fixture
def fake_kb(monkeypatch):
    fake = FakeKB()
    monkeypatch.setattr(kb, "read", fake.read)
    monkeypatch.setattr(kb, "write", fake.write)
    return fake


def test_state_to_prompt_and_node_inputs(fake_kb):
    check = validate_state(_state())
    assert check.ok is True
    assert check.view.task_title == "Add refunds"
    assert check.view.retry_count == 2

    compiled = compile_prompt(check.view, "developer", lessons=[{"fix": "guard total", "signature": "sig"}])
    assert "CodeDelta" in compiled.text
    assert compiled.prefix_hash == compile_prompt(check.view, "developer").prefix_hash
    assert compiled.tokens_by_section

    with patch("knowledge.adapter.assemble_context", return_value=SimpleNamespace(context="ctx", files=["src/refunds.ts"])), \
         patch("knowledge.adapter.guarded_route", return_value=RouteDecision("small", 0.1, "standard task", "developer")), \
         patch("knowledge.adapter.check_budget", return_value=BudgetStatus(1.0, 10.0, 9.0, "ok")), \
         patch("knowledge.adapter.lookup_lessons", return_value=[{"fix": "guard total"}]):
        inputs = build_node_inputs(_state(), "developer")

    assert inputs["model"] == "small"
    assert inputs["files"] == ["src/refunds.ts"]
    assert inputs["state_ok"] is True
    assert inputs["escalation_hint"] is None
    assert inputs["prompt"]


def test_lessons_guard_and_escalation(fake_kb):
    assert error_signature(TRACE) == error_signature(TRACE.replace("/app", "/srv").replace(":10:5", ":99:12"))
    assert record_lesson(TRACE, "guard the optional value", ["src/a.ts"], SESSION) is True
    assert lookup_lessons(TRACE)[0]["fix"] == "guard the optional value"

    with patch.object(symbols, "_fetch_symbols", return_value={"RefundModal": 1}), \
         patch.object(symbols, "_record_guard", lambda *a, **k: None):
        clean = check_symbols('import { RefundModal } from "./ui/refunds";', "ts")
        dirty = check_symbols('import { RefundModl } from "./ui/refunds";', "ts")
    assert clean.ok is True
    assert dirty.ok is False
    assert dirty.unknown[0].suggestion == "RefundModal"

    check = validate_state({**_state(retry=3), "graphStatus": "BLOCKED"})
    with patch("knowledge.escalation.check_budget", return_value=BudgetStatus(1.0, 10.0, 9.0, "ok")), \
         patch("knowledge.escalation.cost_by_node", return_value={"developer": 1.0}):
        packet = build_packet(check.view, "retries_exhausted", SESSION)
    assert packet["reason"] == "retries_exhausted"
    assert packet["ticket_id"] == "T-100"
    assert "T-100" in to_slack_payload(packet)["text"]
    assert notify(packet, send=False) is False
    with patch("knowledge.escalation._connect", lambda: FakeConn()), \
         patch("knowledge.escalation.log_event", lambda *a, **k: None):
        assert save_packet(packet) is True


def test_outcomes_retrain_scorecard_replay(tmp_path, monkeypatch):
    log = []
    monkeypatch.setattr(outcomes, "_connect", lambda: FakeConn(log))
    assert record_outcome(SESSION, "developer", "add refunds", "small", 0.1, "pass", ticket_id="T-100") is True

    rows = [("s1", "T-100", "developer", "task", "small", 0.1, 0.5, "abc", 1, "pass", 0.01, "ts")]
    monkeypatch.setattr(outcomes, "_connect", lambda: FakeConn(rows=rows))
    assert fetch_outcomes(SESSION)[0]["final_state"] == "pass"

    dataset = tmp_path / "dataset.csv"
    result = retrain(
        [
            {"task_text": "easy", "node": "developer", "model": "small", "final_state": "pass"},
            {"task_text": "hard", "node": "developer", "model": "large", "final_state": "fail"},
        ],
        out_path=dataset,
        min_rows=2,
    )
    assert result["retrain"] is True and result["written"] == 2

    monkeypatch.setattr(scorecard, "usage_summary", lambda sid: {"total_usd": 1.0, "baseline_all_large_usd": 4.0, "saved_usd": 3.0, "saved_pct": 75.0, "alerts": []})
    monkeypatch.setattr(scorecard, "check_budget", lambda sid: SimpleNamespace(state="ok", remaining_usd=9.0))
    monkeypatch.setattr(scorecard, "fetch_outcomes", lambda **kwargs: [{"model": "small", "final_state": "pass"}])
    scalars = iter([4, 0, 1])
    monkeypatch.setattr(scorecard, "_scalar", lambda sql, params: next(scalars))
    card = scorecard.build_scorecard(SESSION)
    assert card["grade"] in {"A", "B"}
    assert card["guards"]["block_rate"] == 0.0
    assert card["routing"]["escalations"] == 1

    monkeypatch.setattr(replay, "_connect", lambda: FakeConn(rows=[(1, "route", '{"model": "small"}', "ts")]))
    monkeypatch.setattr(replay, "fetch_outcomes", lambda **kwargs: [{"final_state": "pass"}])
    timeline = replay.replay_session(SESSION)
    assert timeline["summary"]["event_count"] == 1
    assert timeline["events"][0]["payload"] == {"model": "small"}


def test_degraded_mode_returns_safe_defaults():
    with patch("knowledge.adapter.assemble_context", side_effect=RuntimeError("offline")):
        inputs = build_node_inputs(_state(), "developer")
    # A retrieval failure empties context; routing and prompt stay intact.
    assert inputs["context"] == ""
    assert inputs["prompt"]
    assert inputs["state_ok"] is True
    assert inputs["model"] == SMALL_MODEL

    with patch.object(symbols, "_fetch_symbols", side_effect=RuntimeError("db down")):
        report = check_symbols("const x = 1;", "ts")
    assert report.ok is True
    assert report.detail == "guard unavailable"

    offline = lambda: (_ for _ in ()).throw(RuntimeError("offline"))
    with patch.object(outcomes, "_connect", offline):
        assert record_outcome(SESSION, "developer", "x", "small", 0.1, "pass") is False

    with patch.object(replay, "_connect", offline), patch.object(replay, "fetch_outcomes", lambda **k: []):
        degraded = replay.replay_session(SESSION)
    assert degraded["events"] == []
    assert degraded["summary"]["event_count"] == 0
