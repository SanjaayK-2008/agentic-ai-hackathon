import json
import logging
import sys
from pathlib import Path

try:
    import matplotlib.pyplot as plt
    import matplotlib
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent


def _load_json(rel_path: str) -> dict | list | None:
    p = ROOT / rel_path
    if not p.exists():
        log.info("File not found, skipping: %s", p)
        return None
    try:
        with p.open() as f:
            return json.load(f)
    except Exception as exc:
        log.warning("Could not load %s: %s", p, exc)
        return None


def _base_fig():
    matplotlib.rcParams.update({"font.size": 14})
    fig, ax = plt.subplots(figsize=(16, 9))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.yaxis.grid(False)
    ax.xaxis.grid(False)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    return fig, ax


def fig_retrieval_ablation(eval_results: dict, out_dir: Path) -> str | None:
    required = [
        "vector_hit@3", "hybrid_hit@3", "hybrid_rerank_hit@3",
        "vector_mrr", "hybrid_mrr", "hybrid_rerank_mrr",
    ]
    if not all(k in eval_results for k in required):
        log.info("retrieval_ablation: missing keys in eval_results, skipping")
        return None

    labels = ["Vector", "Hybrid", "Hybrid+Rerank"]
    hit3 = [eval_results["vector_hit@3"], eval_results["hybrid_hit@3"], eval_results["hybrid_rerank_hit@3"]]
    mrr = [eval_results["vector_mrr"], eval_results["hybrid_mrr"], eval_results["hybrid_rerank_mrr"]]

    import numpy as np
    x = np.arange(len(labels))
    width = 0.35

    fig, ax = _base_fig()
    ax.bar(x - width / 2, hit3, width, label="Hit@3", color="#4C72B0")
    ax.bar(x + width / 2, mrr, width, label="MRR", color="#DD8452")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Score")
    ax.set_title("Hybrid+rerank achieves best retrieval quality", fontsize=16, fontweight="bold")
    ax.legend()
    fig.text(
        0.5, 0.01,
        "Data: knowledge/eval/results.json (20 tasks, own corpus)",
        ha="center", fontsize=10, color="gray",
    )
    out = out_dir / "retrieval_ablation.png"
    fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    log.info("Saved %s", out)
    return str(out)


def _router_rows(router_eval: dict) -> list[dict]:
    rows = router_eval.get("all_rows")
    if isinstance(rows, dict):
        return [{**rows, "threshold": router_eval.get("threshold", "current")}]
    if isinstance(rows, list):
        return [r for r in rows if isinstance(r, dict)]
    return []


def fig_router_tradeoff(router_eval: dict, out_dir: Path) -> str | None:
    rows = _router_rows(router_eval)
    if not rows:
        log.info("router_tradeoff: missing all_rows in router_eval, skipping")
        return None

    thresholds = [r.get("threshold", i) for i, r in enumerate(rows)]
    pct_small = [r.get("pct_routed_small", 0) for r in rows]
    hard_wrong = [r.get("hard_wrongly_small_pct", 0) for r in rows]

    import numpy as np
    x = np.arange(len(rows))
    width = 0.35
    labels = [str(t) for t in thresholds]

    fig, ax = _base_fig()
    ax.bar(x - width / 2, pct_small, width, label="% Routed Small", color="#4C72B0")
    ax.bar(x + width / 2, hard_wrong, width, label="Hard Wrongly Small %", color="#C44E52")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=45, ha="right")
    ax.set_ylabel("Percentage")
    ax.set_title("Router saves cost with low hard-task error rate", fontsize=16, fontweight="bold")
    ax.legend()
    fig.text(
        0.5, 0.01,
        "Data: knowledge/router/eval.json (synthetic dataset)",
        ha="center", fontsize=10, color="gray",
    )
    out = out_dir / "router_tradeoff.png"
    fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    log.info("Saved %s", out)
    return str(out)


def fig_cost_comparison(router_eval: dict, out_dir: Path) -> str | None:
    rows = _router_rows(router_eval)
    if not rows:
        log.info("cost_comparison: missing all_rows in router_eval, skipping")
        return None

    thresholds = [r.get("threshold", i) for i, r in enumerate(rows)]
    cost = [r.get("cost_usd", 0) for r in rows]
    baseline = [r.get("cost_baseline_all_large_usd", 0) for r in rows]

    import numpy as np
    x = np.arange(len(rows))
    width = 0.35
    labels = [str(t) for t in thresholds]

    fig, ax = _base_fig()
    ax.bar(x - width / 2, cost, width, label="Routed Cost (USD)", color="#55A868")
    ax.bar(x + width / 2, baseline, width, label="Baseline All-Large (USD)", color="#C44E52")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=45, ha="right")
    ax.set_ylabel("Cost (USD)")
    ax.set_title("Guarded routing reduces LLM cost", fontsize=16, fontweight="bold")
    ax.legend()
    fig.text(
        0.5, 0.01,
        "Data: knowledge/router/eval.json (synthetic dataset)",
        ha="center", fontsize=10, color="gray",
    )
    out = out_dir / "cost_comparison.png"
    fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    log.info("Saved %s", out)
    return str(out)


def fig_cost_by_node(demo_output: dict, out_dir: Path) -> str | None:
    by_node = demo_output.get("by_node")
    if not by_node:
        log.info("cost_by_node: missing by_node in demo_output, skipping")
        return None

    nodes = list(by_node.keys())
    costs = [by_node[n].get("usd", 0) if isinstance(by_node[n], dict) else float(by_node[n]) for n in nodes]

    fig, ax = _base_fig()
    ax.bar(nodes, costs, color="#4C72B0")
    ax.set_ylabel("Cost (USD)")
    ax.set_title("Cost per Node", fontsize=16, fontweight="bold")
    plt.xticks(rotation=45, ha="right")
    fig.text(
        0.5, 0.01,
        "Data: knowledge/demo/output.json",
        ha="center", fontsize=10, color="gray",
    )
    out = out_dir / "cost_by_node.png"
    fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    log.info("Saved %s", out)
    return str(out)


def write_captions(generated: dict[str, str | None], eval_results, router_eval, demo_output, out_dir: Path) -> None:
    lines = ["# Figure Captions\n"]

    if generated.get("retrieval_ablation") and eval_results:
        h3 = eval_results.get("hybrid_rerank_hit@3", "N/A")
        mrr = eval_results.get("hybrid_rerank_mrr", "N/A")
        lines.append(f"## retrieval_ablation.png\nHybrid+rerank retrieval achieves Hit@3={h3} and MRR={mrr} on 20 tasks from the own corpus, outperforming pure vector and hybrid baselines. Source: knowledge/eval/results.json.\n")

    if generated.get("router_tradeoff") and router_eval:
        rows = _router_rows(router_eval)
        if rows:
            best = min(rows, key=lambda r: r.get("hard_wrongly_small_pct", 1))
            lines.append(f"## router_tradeoff.png\nAt threshold {best.get('threshold','?')}, the router sends {best.get('pct_routed_small','?')}% of queries to the small model with only {best.get('hard_wrongly_small_pct','?')}% hard tasks misclassified. Source: knowledge/router/eval.json.\n")

    if generated.get("cost_comparison") and router_eval:
        rows = _router_rows(router_eval)
        if rows:
            best = min(rows, key=lambda r: r.get("cost_usd", float("inf")))
            lines.append(f"## cost_comparison.png\nGuarded routing achieves a minimum cost of ${best.get('cost_usd','?'):.4f} USD vs baseline ${best.get('cost_baseline_all_large_usd','?'):.4f} USD at threshold {best.get('threshold','?')}. Source: knowledge/router/eval.json.\n")

    if generated.get("cost_by_node") and demo_output:
        by_node = demo_output.get("by_node", {})
        total = sum(v.get("usd", 0) if isinstance(v, dict) else float(v) for v in by_node.values())
        lines.append(f"## cost_by_node.png\nEnd-to-end demo cost breakdown by node; total ${total:.4f} USD across {len(by_node)} nodes. Source: knowledge/demo/output.json.\n")

    out = out_dir / "captions.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    log.info("Saved %s", out)


def main() -> None:
    if not MATPLOTLIB_AVAILABLE:
        log.error("matplotlib is not installed; install it with: pip install matplotlib")
        sys.exit(1)

    eval_results = _load_json("knowledge/eval/results.json")
    router_metrics = _load_json("knowledge/router/metrics.json")
    router_eval = _load_json("knowledge/router/eval.json")
    demo_output = _load_json("knowledge/demo/output.json")

    _ = router_metrics  # loaded for completeness, not plotted directly

    out_dir = ROOT / "docs" / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)

    generated: dict[str, str | None] = {}
    generated["retrieval_ablation"] = fig_retrieval_ablation(eval_results or {}, out_dir)
    generated["router_tradeoff"] = fig_router_tradeoff(router_eval or {}, out_dir)
    generated["cost_comparison"] = fig_cost_comparison(router_eval or {}, out_dir)
    generated["cost_by_node"] = fig_cost_by_node(demo_output or {}, out_dir)

    write_captions(generated, eval_results, router_eval, demo_output, out_dir)


if __name__ == "__main__":
    main()
