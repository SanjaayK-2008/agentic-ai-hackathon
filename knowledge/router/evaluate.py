import json
import logging
from pathlib import Path
import random
import sys
from typing import Any, Dict, List

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.metering.pricing import cost_usd, get_pricing_status
from knowledge.router.loader import load_dataset
from knowledge.router.router import DifficultyRouter

logger = logging.getLogger("knowledge.evaluate")
EVAL_JSON_PATH = Path(__file__).resolve().parent / "eval.json"


def evaluate_split(router: DifficultyRouter, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {}

    total = len(rows)
    routed_small_cnt = 0
    hard_to_small_cnt = 0
    easy_to_large_cnt = 0
    total_hard = sum(1 for r in rows if r["label"] == "hard")
    total_easy = total - total_hard

    cost_actual = 0.0
    cost_all_large = 0.0

    for r in rows:
        d = router.route(r["task_text"], r.get("node", "developer"), r.get("num_files", 1), bool(r.get("has_new_api", 0)))
        is_small = (d.model == SMALL_MODEL)

        if is_small:
            routed_small_cnt += 1
            cost_actual += cost_usd(SMALL_MODEL, 800, 300)
        else:
            cost_actual += cost_usd(LARGE_MODEL, 800, 600)

        cost_all_large += cost_usd(LARGE_MODEL, 800, 600)

        if r["label"] == "hard" and is_small:
            hard_to_small_cnt += 1
        elif r["label"] == "easy" and not is_small:
            easy_to_large_cnt += 1

    pct_small = round((routed_small_cnt / total) * 100.0, 2)
    pct_hard_error = round((hard_to_small_cnt / max(1, total_hard)) * 100.0, 2)
    pct_easy_large = round((easy_to_large_cnt / max(1, total_easy)) * 100.0, 2)
    saved_pct = round(((cost_all_large - cost_actual) / max(0.0001, cost_all_large)) * 100.0, 2)

    return {
        "total_rows": total,
        "pct_routed_small": pct_small,
        "hard_wrongly_small_count": hard_to_small_cnt,
        "hard_wrongly_small_pct": pct_hard_error,
        "easy_sent_large_count": easy_to_large_cnt,
        "easy_sent_large_pct": pct_easy_large,
        "cost_usd": round(cost_actual, 4),
        "cost_baseline_all_large_usd": round(cost_all_large, 4),
        "cost_savings_pct": saved_pct,
    }


def run_evaluation() -> Dict[str, Any]:
    base_dir = Path(__file__).resolve().parent
    paths = [p for p in [base_dir / "tasks_real.csv", base_dir / "tasks_synthetic.csv"] if p.is_file()]
    all_rows = load_dataset(paths)

    # 20% stratified holdout
    random.seed(42)
    easy_rows = [r for r in all_rows if r["label"] == "easy"]
    hard_rows = [r for r in all_rows if r["label"] == "hard"]
    random.shuffle(easy_rows)
    random.shuffle(hard_rows)

    test_rows = easy_rows[: int(len(easy_rows) * 0.2)] + hard_rows[: int(len(hard_rows) * 0.2)]
    real_test_rows = [r for r in test_rows if "git" in r.get("source", "")]

    router = DifficultyRouter()
    pricing_ok = get_pricing_status()
    if not pricing_ok:
        print("Note: using placeholder prices (unverified pricing file)")

    all_metrics = evaluate_split(router, test_rows)
    real_metrics = evaluate_split(router, real_test_rows) if real_test_rows else {}

    results = {
        "pricing_verified": pricing_ok,
        "all_rows": all_metrics,
        "real_rows": real_metrics,
        "pct_routed_small": all_metrics.get("pct_routed_small", 0.0),
        "hard_to_small_pct": all_metrics.get("hard_wrongly_small_pct", 0.0),
    }

    print("\n## Router Evaluation on 20% Held-out Split\n")
    print("| Split | Total | % Routed Small | Hard Sent Small (Cnt/%) | Easy Sent Large (Cnt/%) | Est. Savings |")
    print("|---|---|---|---|---|---|")
    print(f"| All Rows | {all_metrics.get('total_rows', 0)} | {all_metrics.get('pct_routed_small', 0)}% | {all_metrics.get('hard_wrongly_small_count', 0)} ({all_metrics.get('hard_wrongly_small_pct', 0)}%) | {all_metrics.get('easy_sent_large_count', 0)} ({all_metrics.get('easy_sent_large_pct', 0)}%) | {all_metrics.get('cost_savings_pct', 0)}% |")
    if real_metrics:
        print(f"| Real Rows | {real_metrics.get('total_rows', 0)} | {real_metrics.get('pct_routed_small', 0)}% | {real_metrics.get('hard_wrongly_small_count', 0)} ({real_metrics.get('hard_wrongly_small_pct', 0)}%) | {real_metrics.get('easy_sent_large_count', 0)} ({real_metrics.get('easy_sent_large_pct', 0)}%) | {real_metrics.get('cost_savings_pct', 0)}% |")

    EVAL_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(EVAL_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    return results


if __name__ == "__main__":
    run_evaluation()
