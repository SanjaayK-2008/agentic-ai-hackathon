"""Offline tests for the session scorecard."""
from types import SimpleNamespace

from knowledge.config import SMALL_MODEL
from knowledge.metering import scorecard
from knowledge.metering.scorecard import _grade, _score, build_scorecard


def _outcome(state="pass"):
    return {"model": SMALL_MODEL, "final_state": state}


def _summary(saved_pct=50.0):
    return {
        "total_usd": 1.5,
        "baseline_all_large_usd": 3.0,
        "saved_usd": 1.5,
        "saved_pct": saved_pct,
        "alerts": [],
    }


def test_build_scorecard_combines_sections(monkeypatch):
    monkeypatch.setattr(scorecard, "usage_summary", lambda sid: _summary())
    monkeypatch.setattr(
        scorecard, "check_budget", lambda sid: SimpleNamespace(state="ok", remaining_usd=8.5)
    )
    monkeypatch.setattr(scorecard, "fetch_outcomes", lambda **kwargs: [_outcome(), _outcome()])
    scalars = iter([10, 1, 2])
    monkeypatch.setattr(scorecard, "_scalar", lambda sql, params: next(scalars))

    card = build_scorecard("s1")

    assert card["session_id"] == "s1"
    assert card["cost"]["total_usd"] == 1.5
    assert card["cost"]["budget_state"] == "ok"
    assert card["routing"]["decisions"] == 2
    assert card["routing"]["escalations"] == 2
    assert card["guards"] == {"events": 10, "blocked": 1, "block_rate": 0.1}
    assert card["score"] == 78.0
    assert card["grade"] == "B"


def test_build_scorecard_degrades_on_failure(monkeypatch):
    def boom(sid):
        raise RuntimeError("no database")

    monkeypatch.setattr(scorecard, "usage_summary", boom)

    card = build_scorecard("s2")

    assert card["grade"] == "D"
    assert card["score"] == 0.0
    assert card["cost"]["total_usd"] == 0.0
    assert card["guards"]["events"] == 0
    assert card["routing"]["decisions"] == 0


def test_grade_boundaries():
    assert _grade(100.0) == "A"
    assert _grade(85.0) == "A"
    assert _grade(84.99) == "B"
    assert _grade(70.0) == "B"
    assert _grade(55.0) == "C"
    assert _grade(54.99) == "D"


def test_score_is_bounded():
    assert _score(300.0, 1.0, 0.0) == 100.0
    assert _score(0.0, 0.0, 0.0) == 20.0
    assert _score(0.0, 0.0, 1.0) == 0.0
