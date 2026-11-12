from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.router.router import DifficultyRouter


@pytest.fixture
def router():
    r = DifficultyRouter(model_path="non_existent_file.joblib")
    # Stub bundle
    mock_model = MagicMock()
    mock_model.predict_proba.return_value = [[0.8, 0.2]]
    r._bundle = {"model": mock_model, "threshold": 0.5}
    return r


def test_easy_dev_task_routes_small(router):
    router._bundle["model"].predict_proba.return_value = [[0.85, 0.15]]
    decision = router.route("fix typo in button text", node="developer")
    assert decision.model == SMALL_MODEL
    assert decision.p_hard < 0.5


def test_hard_payment_task_routes_large(router):
    router._bundle["model"].predict_proba.return_value = [[0.1, 0.9]]
    decision = router.route("process credit card payment transaction", node="developer")
    assert decision.model == LARGE_MODEL
    assert decision.p_hard >= 0.5


def test_architect_always_large(router):
    decision = router.route("update text", node="architect")
    assert decision.model == LARGE_MODEL
    assert decision.reason == "high-reasoning node"


def test_borderline_security_routes_large(router):
    # p_hard 0.35 (> 0.3)
    router._bundle["model"].predict_proba.return_value = [[0.65, 0.35]]
    decision = router.route("inspect authorization header", node="security")
    assert decision.model == LARGE_MODEL
    assert decision.reason == "sensitive security task"


def test_missing_model_file_fails_safe_large():
    router_missing = DifficultyRouter(model_path=Path("does_not_exist_xyz.joblib"))
    router_missing._bundle = None
    decision = router_missing.route("critical payment flow", node="developer")
    assert decision.model == LARGE_MODEL
    assert decision.reason == "fail safe"


def test_p_hard_in_unit_interval(router):
    router._bundle["model"].predict_proba.return_value = [[0.3, 0.7]]
    decision = router.route("some task", node="developer")
    assert 0.0 <= decision.p_hard <= 1.0


def test_identical_input_gives_identical_decision(router):
    router._bundle["model"].predict_proba.return_value = [[0.4, 0.6]]
    d1 = router.route("deterministic task", node="developer")
    d2 = router.route("deterministic task", node="developer")
    assert d1.model == d2.model
    assert d1.p_hard == d2.p_hard
    assert d1.reason == d2.reason
