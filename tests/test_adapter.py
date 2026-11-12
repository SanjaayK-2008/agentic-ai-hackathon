from unittest.mock import MagicMock, patch
import pytest

from knowledge.adapter import build_node_inputs
from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.contracts import ContextResult, RouteDecision


@pytest.fixture
def base_state():
    return {
        "session_id": "sess-test",
        "ticket_id": "T-100",
        "current_task": {
            "title": "Fix Button Color",
            "description": "Align button color with token specs",
            "target_files": ["ui/PrimaryButton.tsx"],
        },
        "retry_count": 0,
        "compiler_error_trace": None,
    }


def test_normal_task(base_state):
    mock_c = ContextResult(context="contract context", files=["ui/PrimaryButton.tsx"])
    mock_r = RouteDecision(model=SMALL_MODEL, p_hard=0.1, reason="easy", node="developer")

    with patch("knowledge.adapter.assemble_context", return_value=mock_c):
        with patch("knowledge.adapter.guarded_route", return_value=mock_r):
            res = build_node_inputs(base_state, "developer")
            assert res["context"] == "contract context"
            assert res["files"] == ["ui/PrimaryButton.tsx"]
            assert res["model"] == SMALL_MODEL
            assert res["p_hard"] == 0.1
            assert "budget_state" in res


def test_retry_with_trace(base_state):
    base_state["retry_count"] = 1
    base_state["compiler_error_trace"] = "TypeError: Cannot read property of undefined\n  at site-packages/fake.py\n  at app.tsx:10"

    with patch("knowledge.adapter.assemble_context") as mock_assemble:
        mock_assemble.return_value = ContextResult(context="c", files=["ui/PrimaryButton.tsx"])
        with patch("knowledge.adapter.guarded_route", return_value=RouteDecision(model=SMALL_MODEL, p_hard=0.2, reason="ok", node="developer")):
            build_node_inputs(base_state, "developer")
            call_query = mock_assemble.call_args[0][0]
            assert "Error Trace:" in call_query
            assert "app.tsx:10" in call_query
            assert "site-packages" not in call_query  # stripped internal framework line


def test_missing_task():
    state_without_task = {"session_id": "sess-empty"}
    res = build_node_inputs(state_without_task, "developer")
    assert res["context"] == ""
    assert res["files"] == []
    assert res["model"] == LARGE_MODEL


def test_budget_exceeded_passes_through(base_state):
    mock_exceeded = RouteDecision(model=None, p_hard=1.0, reason="budget exceeded - escalate to human", node="developer")
    with patch("knowledge.adapter.assemble_context", return_value=ContextResult(context="", files=[])):
        with patch("knowledge.adapter.guarded_route", return_value=mock_exceeded):
            res = build_node_inputs(base_state, "developer")
            assert res["model"] is None
            assert "budget_state" in res


def test_extra_unknown_state_fields_tolerated(base_state):
    base_state["unknown_metadata"] = {"extra_data": 12345}
    base_state["unrelated_flag"] = True

    with patch("knowledge.adapter.assemble_context", return_value=ContextResult(context="ok", files=[])):
        with patch("knowledge.adapter.guarded_route", return_value=RouteDecision(model=SMALL_MODEL, p_hard=0.1, reason="ok", node="developer")):
            res = build_node_inputs(base_state, "developer")
            assert res["model"] == SMALL_MODEL
            assert "unknown_metadata" not in res
