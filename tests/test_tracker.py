from unittest.mock import MagicMock, patch
import pytest

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.metering.pricing import get_pricing_status
from knowledge.metering.tracker import baseline_all_large_cost, savings, total_cost, track_node


def test_track_node_writes_row_and_returns_result():
    recorded = []

    def mock_record(rec):
        recorded.append(rec)

    with patch("knowledge.metering.tracker.record_usage", side_effect=mock_record):
        @track_node("developer")
        def mock_llm_call(prompt: str, **kwargs):
            return "completion text", {"model": SMALL_MODEL, "input_tokens": 100, "output_tokens": 50}

        res, usage = mock_llm_call("hello", session_id="s1", ticket_id="t1")
        assert res == "completion text"
        assert len(recorded) == 1
        assert recorded[0].node == "developer"
        assert recorded[0].input_tokens == 100


def test_failing_db_write_does_not_break_wrapped_call():
    with patch("knowledge.metering.tracker.get_conn", side_effect=RuntimeError("DB down")):
        @track_node("qa")
        def failing_db_call(prompt: str, **kwargs):
            return "ok", {"model": SMALL_MODEL, "input_tokens": 10, "output_tokens": 10}

        res, _ = failing_db_call("test", session_id="s2")
        assert res == "ok"


def test_savings_computation():
    # 2 rows with small model: 1,000,000 input & 1,000,000 output
    # small cost = 0.25 + 1.25 = 1.50
    # large cost = 3.00 + 15.00 = 18.00
    # savings = 18.00 - 1.50 = 16.50
    mock_rows = [
        ("developer", SMALL_MODEL, 1_000_000, 1_000_000, 100.0, 0.1),
    ]
    with patch("knowledge.metering.tracker.get_session_rows", return_value=mock_rows):
        tot = total_cost("s3")
        base = baseline_all_large_cost("s3")
        sav = savings("s3")
        assert tot == 1.5
        assert base == 18.0
        assert sav["saved_usd"] == 16.5
        assert sav["saved_pct"] == round((16.5 / 18.0) * 100.0, 2)


def test_pricing_verified_reflects_file():
    status = get_pricing_status()
    sav = savings("s_any")
    assert sav["pricing_verified"] == status
