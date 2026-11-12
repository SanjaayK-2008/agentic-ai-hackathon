from unittest.mock import patch
import pytest

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.contracts import BudgetStatus, RouteDecision
from knowledge.metering.budget import check_budget
from knowledge.router.guarded_route import guarded_route


def test_budget_state_ok():
    with patch("knowledge.metering.budget.total_cost", return_value=5.0):
        bs = check_budget("s1", limit_usd=10.0)
        assert bs.state == "ok"
        assert bs.remaining_usd == 5.0


def test_budget_state_warn():
    with patch("knowledge.metering.budget.total_cost", return_value=8.5):
        bs = check_budget("s2", limit_usd=10.0)
        assert bs.state == "warn"


def test_budget_state_exceeded():
    with patch("knowledge.metering.budget.total_cost", return_value=10.5):
        bs = check_budget("s3", limit_usd=10.0)
        assert bs.state == "exceeded"
        assert bs.remaining_usd == 0.0


def test_guarded_route_exceeded_escalates():
    with patch("knowledge.router.guarded_route.check_budget", return_value=BudgetStatus(12.0, 10.0, 0.0, "exceeded")):
        decision = guarded_route("s3", "do task", node="developer")
        assert decision.model is None
        assert "escalate to human" in decision.reason


def test_never_downgrade_critical_nodes_on_warn():
    mock_warn = BudgetStatus(8.5, 10.0, 1.5, "warn")
    mock_large = RouteDecision(model=LARGE_MODEL, p_hard=0.9, reason="hard", node="security")

    with patch("knowledge.router.guarded_route.check_budget", return_value=mock_warn):
        with patch.object(guarded_route.__globals__["_router"], "route", return_value=mock_large):
            # Security node
            d_sec = guarded_route("s4", "security audit", node="security")
            assert d_sec.model == LARGE_MODEL

            # Architect node
            d_arch = guarded_route("s4", "system design", node="architect")
            assert d_arch.model == LARGE_MODEL

            # Developer node downgrades
            d_dev = guarded_route("s4", "code task", node="developer")
            assert d_dev.model == SMALL_MODEL
            assert "downgraded" in d_dev.reason


def test_unknown_session_defaults_to_ok():
    with patch("knowledge.metering.tracker.get_session_rows", return_value=[]):
        bs = check_budget("unknown_session_123", limit_usd=10.0)
        assert bs.state == "ok"
        assert bs.spent_usd == 0.0


# --- Retry-aware escalation tests (B) ---

def test_retry_count_2_uses_large_model():
    ok_budget = BudgetStatus(0, 10, 10, "ok")
    small_decision = RouteDecision(SMALL_MODEL, 0.1, "easy", "developer")
    with patch("knowledge.router.guarded_route.check_budget", return_value=ok_budget):
        with patch("knowledge.router.guarded_route.detect_runaway", return_value=[]):
            with patch.object(guarded_route.__globals__["_router"], "route", return_value=small_decision):
                result = guarded_route("sess", "task", node="developer", retry_count=2)
    assert result.model == LARGE_MODEL
    assert "failed twice" in result.reason


def test_retry_count_3_escalates_to_human():
    ok_budget = BudgetStatus(0, 10, 10, "ok")
    with patch("knowledge.router.guarded_route.check_budget", return_value=ok_budget):
        with patch("knowledge.router.guarded_route.detect_runaway", return_value=[]):
            result = guarded_route("sess2", "task", node="developer", retry_count=3)
    assert result.model is None
    assert "repeated failure" in result.reason


def test_same_error_signature_twice_escalates():
    ok_budget = BudgetStatus(0, 10, 10, "ok")
    small_decision = RouteDecision(SMALL_MODEL, 0.1, "easy", "developer")
    with patch("knowledge.router.guarded_route.check_budget", return_value=ok_budget):
        with patch("knowledge.router.guarded_route.detect_runaway", return_value=[]):
            with patch.object(guarded_route.__globals__["_router"], "route", return_value=small_decision):
                guarded_route("sess3", "task", node="developer", retry_count=1, last_error_signature="abc123")
                result = guarded_route("sess3", "task", node="developer", retry_count=1, last_error_signature="abc123")
    assert result.model is None
    assert "repeated failure" in result.reason


def test_retry_count_1_still_uses_small_model():
    ok_budget = BudgetStatus(0, 10, 10, "ok")
    small_decision = RouteDecision(SMALL_MODEL, 0.1, "easy", "developer")
    with patch("knowledge.router.guarded_route.check_budget", return_value=ok_budget):
        with patch("knowledge.router.guarded_route.detect_runaway", return_value=[]):
            with patch.object(guarded_route.__globals__["_router"], "route", return_value=small_decision):
                result = guarded_route("sess4", "task", node="developer", retry_count=1)
    assert result.model == SMALL_MODEL


# --- Runaway detector tests (C) ---

from datetime import datetime, timezone
from knowledge.metering.tracker import detect_runaway


def test_detect_runaway_burst():
    now = datetime.now(timezone.utc)
    rows = [("developer", "small", 100, 100, 0.5, 0.1, now) for _ in range(10)]
    with patch("knowledge.metering.tracker.get_session_rows_timed", return_value=rows):
        alerts = detect_runaway("sess", window_s=60, max_calls=8, max_tokens=60000)
    assert any(a["type"] == "burst" for a in alerts)


def test_detect_runaway_token_spike():
    now = datetime.now(timezone.utc)
    rows = [("developer", "large", 20000, 20000, 1.0, 0.9, now) for _ in range(2)]
    with patch("knowledge.metering.tracker.get_session_rows_timed", return_value=rows):
        alerts = detect_runaway("sess", window_s=60, max_calls=100, max_tokens=60000)
    assert any(a["type"] == "token_spike" for a in alerts)


def test_detect_runaway_normal_no_alerts():
    now = datetime.now(timezone.utc)
    rows = [("developer", "small", 50, 50, 0.3, 0.1, now) for _ in range(3)]
    with patch("knowledge.metering.tracker.get_session_rows_timed", return_value=rows):
        alerts = detect_runaway("sess", window_s=60, max_calls=8, max_tokens=60000)
    assert alerts == []
