import argparse
import json
import logging
from pathlib import Path
import sys
import time
from typing import Any, Dict, List

try:
    from knowledge.db import get_conn
    from knowledge.retrieve import search
except ImportError:
    from .db import get_conn
    from .retrieve import search

logger = logging.getLogger("knowledge.eval")


def matches(gold: str, returned: str) -> bool:
    g, r = gold.replace("\\", "/").lower(), returned.replace("\\", "/").lower()
    return g == r or r.endswith(g) or g.endswith(r) or Path(g).name == Path(r).name


def validate_db(tasks: List[Dict[str, Any]]) -> None:
    golds = {g.replace("\\", "/") for t in tasks for g in t["gold_files"]}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT source_path FROM chunks;")
            db_paths = {r[0].replace("\\", "/") for r in cur.fetchall()}
    missing = [g for g in golds if not any(matches(g, d) for d in db_paths)]
    if missing:
        sys.stderr.write(f"Validation failed: missing gold files in database: {missing}\n")
        sys.exit(1)
    print(f"Validation passed: all {len(golds)} gold files exist in database.")


def evaluate_task(task_obj: Dict[str, Any], mode: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    chunks = search(task_obj["task"], k=10, mode=mode)
    lat = (time.perf_counter() - t0) * 1000.0

    retrieved: List[str] = []
    for c in chunks:
        src = c.get("source_path") or c.get("metadata", {}).get("file_name", "")
        if src and src not in retrieved:
            retrieved.append(src)

    top3 = retrieved[:3]
    golds = task_obj["gold_files"]
    hit = 1.0 if any(any(matches(g, r) for r in top3) for g in golds) else 0.0
    rec = sum(1 for g in golds if any(matches(g, r) for r in top3)) / max(1, len(golds))

    mrr = 0.0
    for idx, r in enumerate(retrieved, 1):
        if any(matches(g, r) for g in golds):
            mrr = 1.0 / idx
            break

    return {"hit@3": hit, "recall@3": rec, "mrr": mrr, "latency_ms": lat, "top3": top3, "retrieved": retrieved}


def run_eval(tasks_path: Path, out_path: Path, validate: bool = False) -> None:
    with open(tasks_path, "r", encoding="utf-8") as f:
        tasks = json.load(f)

    if validate:
        validate_db(tasks)

    modes = ["vector", "hybrid", "hybrid_rerank"]
    categories = sorted(list({t["category"] for t in tasks}))
    results_out: Dict[str, Any] = {}
    table_rows = []
    all_failed: Dict[str, List[Dict[str, Any]]] = {}

    for mode in modes:
        mode_records = []
        failed_tasks = []
        for t in tasks:
            res = evaluate_task(t, mode)
            rec = {**t, **res}
            mode_records.append(rec)
            if res["recall@3"] < 1.0:
                failed_tasks.append({"id": t["id"], "expected": t["gold_files"], "returned": res["top3"]})
        all_failed[mode] = failed_tasks

        def mean(metric: str, recs: List[dict]) -> float:
            return sum(r[metric] for r in recs) / max(1, len(recs))

        o_hit = round(mean("hit@3", mode_records), 4)
        o_rec = round(mean("recall@3", mode_records), 4)
        o_mrr = round(mean("mrr", mode_records), 4)
        o_lat = round(mean("latency_ms", mode_records), 2)

        results_out[f"{mode}_hit@3"] = o_hit
        results_out[f"{mode}_recall@3"] = o_rec
        results_out[f"{mode}_mrr"] = o_mrr
        results_out[f"{mode}_latency_ms"] = o_lat
        table_rows.append(f"| {mode} | **overall** | {o_hit:.4f} | {o_rec:.4f} | {o_mrr:.4f} | {o_lat:.2f} |")

        for cat in categories:
            cat_recs = [r for r in mode_records if r["category"] == cat]
            c_hit, c_rec = mean("hit@3", cat_recs), mean("recall@3", cat_recs)
            c_mrr, c_lat = mean("mrr", cat_recs), mean("latency_ms", cat_recs)
            table_rows.append(f"| {mode} | {cat} | {c_hit:.4f} | {c_rec:.4f} | {c_mrr:.4f} | {c_lat:.2f} |")

    print("\n## Retrieval Evaluation Results\n")
    print("| Mode | Category | Hit@3 | Recall@3 | MRR | Latency (ms) |")
    print("|---|---|---|---|---|---|")
    for row in table_rows:
        print(row)

    print("\n## Failed Tasks (recall@3 < 1.0)\n")
    for mode, fails in all_failed.items():
        print(f"### Mode: {mode} ({len(fails)} failed)")
        for fail in fails:
            print(f"- **{fail['id']}**: expected={fail['expected']}, returned={fail['returned']}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results_out, f, indent=2)


def main() -> None:
    p = argparse.ArgumentParser(description="Evaluate retrieval modes.")
    p.add_argument("--tasks", type=Path, default=Path("knowledge/eval/tasks.json"))
    p.add_argument("--out", type=Path, default=Path("knowledge/eval/results.json"))
    p.add_argument("--validate", action="store_true", help="Validate all gold files exist in DB")
    args = p.parse_args()
    run_eval(args.tasks, args.out, validate=args.validate)


if __name__ == "__main__":
    main()
