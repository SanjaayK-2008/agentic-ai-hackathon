from pathlib import Path
import random
import pytest

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.router.loader import load_dataset
from knowledge.router.router import DEFAULT_MODEL_PATH, DifficultyRouter


def test_router_quality_heldout():
    if not Path(DEFAULT_MODEL_PATH).is_file():
        pytest.skip("model.joblib is missing; skipping quality guard test.")

    router = DifficultyRouter(model_path=DEFAULT_MODEL_PATH)
    base_dir = Path(DEFAULT_MODEL_PATH).parent
    paths = [p for p in [base_dir / "tasks_real.csv", base_dir / "tasks_synthetic.csv"] if p.is_file()]
    all_rows = load_dataset(paths)

    hard_rows = [r for r in all_rows if r["label"] == "hard"]
    assert len(hard_rows) > 0

    random.seed(42)
    random.shuffle(hard_rows)
    test_hard = hard_rows[: int(len(hard_rows) * 0.2)]

    hard_correct = 0
    for r in test_hard:
        d = router.route(r["task_text"], r.get("node", "developer"), r.get("num_files", 1), bool(r.get("has_new_api", 0)))
        if d.model == LARGE_MODEL:
            hard_correct += 1

        # Assert no hard security or payment task is routed small
        is_sec_or_pay = ("security" in r.get("node", "") or any(k in r["task_text"].lower() for k in ["payment", "charge", "auth", "vulnerability"]))
        if is_sec_or_pay:
            assert d.model == LARGE_MODEL, f"Critical task wrongly routed small: {r['task_text']}"

    recall_hard = hard_correct / len(test_hard)
    assert recall_hard >= 0.85, f"Recall on hard tasks {recall_hard:.2f} < 0.85"
