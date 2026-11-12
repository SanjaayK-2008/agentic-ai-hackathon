"""Offline tests for outcome recording, labels and the retrain gate."""
import csv

import pytest

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.router import outcomes
from knowledge.router.outcomes import fetch_outcomes, label_outcome, outcome_stats, record_outcome
from knowledge.router.retrain import build_training_rows, retrain, should_retrain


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


def _row(state="pass", model=SMALL_MODEL, text="do the task", node="developer"):
    return {"session_id": "s1", "ticket_id": "T1", "node": node, "task_text": text,
            "model": model, "p_hard": 0.2, "threshold": 0.5, "model_hash": "abc",
            "retries": 0, "final_state": state, "cost_usd": 0.01, "ts": None}


def test_record_outcome_inserts(monkeypatch):
    log = []
    monkeypatch.setattr(outcomes, "_connect", lambda: FakeConn(log))
    assert record_outcome("s1", "developer", "do x", SMALL_MODEL, 0.2, "pass", ticket_id="T1") is True
    sql, params = log[0]
    assert "INSERT INTO route_outcomes" in sql
    assert params[0] == "s1" and params[1] == "T1"
    assert params[9] == "pass"


def test_record_outcome_rejects_unknown_state(monkeypatch):
    def boom():
        raise AssertionError("should not connect")

    monkeypatch.setattr(outcomes, "_connect", boom)
    assert record_outcome("s1", "developer", "x", SMALL_MODEL, 0.1, "maybe") is False


def test_record_outcome_never_raises(monkeypatch):
    def offline():
        raise RuntimeError("database down")

    monkeypatch.setattr(outcomes, "_connect", offline)
    assert record_outcome("s1", "developer", "x", SMALL_MODEL, 0.1, "fail") is False


def test_fetch_outcomes_maps_columns(monkeypatch):
    rows = [("s1", "T1", "developer", "task", SMALL_MODEL, 0.2, 0.5, "abc", 1, "pass", 0.01, "ts")]
    log = []
    monkeypatch.setattr(outcomes, "_connect", lambda: FakeConn(log, rows))
    found = fetch_outcomes("s1")
    assert found[0]["final_state"] == "pass"
    assert found[0]["model_hash"] == "abc"
    sql, params = log[0]
    assert "WHERE session_id = %s" in sql and "LIMIT %s" in sql
    assert params == ("s1", 500)


def test_label_outcome():
    assert label_outcome(_row("pass", SMALL_MODEL)) == "easy"
    assert label_outcome(_row("pass", LARGE_MODEL)) == "hard"
    assert label_outcome(_row("fail", SMALL_MODEL)) == "hard"
    assert label_outcome(_row("escalated", LARGE_MODEL)) == "hard"


def test_outcome_stats():
    rows = [_row("pass", SMALL_MODEL), _row("fail", SMALL_MODEL), _row("pass", LARGE_MODEL)]
    stats = outcome_stats(rows)
    assert stats["decisions"] == 3
    assert stats["pass_rate"] == pytest.approx(0.6667)
    assert stats["small_share"] == pytest.approx(0.6667)
    assert stats["pass_rate_small"] == 0.5
    assert stats["pass_rate_large"] == 1.0
    assert stats["hard_share"] == pytest.approx(0.6667)
    assert outcome_stats([])["decisions"] == 0


def test_build_training_rows_skips_empty_text():
    rows = build_training_rows([_row("pass", SMALL_MODEL), _row("fail", LARGE_MODEL, text="   ")])
    assert len(rows) == 1
    assert rows[0]["label"] == "easy"
    assert rows[0]["source"] == "outcome"


def test_should_retrain_requires_rows_and_both_labels():
    assert should_retrain([_row()], min_rows=5)["retrain"] is False
    only_easy = [{"label": "easy"} for _ in range(5)]
    assert should_retrain(only_easy, min_rows=5)["retrain"] is False
    mixed = [{"label": "easy"}, {"label": "hard"}, {"label": "easy"}, {"label": "hard"}, {"label": "easy"}]
    decision = should_retrain(mixed, min_rows=5)
    assert decision["retrain"] is True
    assert decision["rows"] == 5


def test_retrain_dry_run_writes_dataset(tmp_path):
    outcomes_rows = [_row("pass", SMALL_MODEL), _row("fail", SMALL_MODEL)]
    target = tmp_path / "dataset.csv"
    result = retrain(outcomes_rows, out_path=target, dry_run=True, min_rows=2)
    assert result["retrain"] is True
    assert result["written"] == 2
    assert result["trained"] is False
    with open(target, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["label"] for r in rows] == ["easy", "hard"]


def test_retrain_skips_when_not_enough_rows(tmp_path):
    result = retrain([_row()], out_path=tmp_path / "x.csv", dry_run=True)
    assert result["retrain"] is False
    assert result["written"] == 0
    assert result["path"] is None


def test_retrain_never_raises():
    result = retrain(outcomes=42)  # type: ignore[arg-type]
    assert result["retrain"] is False
    assert result["trained"] is False
