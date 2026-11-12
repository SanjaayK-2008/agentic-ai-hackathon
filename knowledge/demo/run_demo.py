"""Deterministic offline demo of the knowledge layer (no DB, no network, no LLM)."""
import argparse
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.contracts import BudgetStatus, RouteDecision  # noqa: E402
from knowledge.escalation import build_packet, notify, to_slack_payload  # noqa: E402
from knowledge.guards import symbols  # noqa: E402
from knowledge.guards.symbols import check_symbols  # noqa: E402
from knowledge.prompt_compiler import compile_prompt  # noqa: E402
from knowledge.router.guarded_route import guarded_route  # noqa: E402
from knowledge.state import validate_state  # noqa: E402

log = logging.getLogger("demo")
SESSION = "11111111-1111-1111-1111-111111111111"


def _state(title: str, retry: int = 0, status: str = "CODING", trace: str | None = None) -> dict:
    return {
        "ticketId": "T-DEMO",
        "sessionId": SESSION,
        "originalPrompt": title,
        "workspaceDir": "/tmp/demo",
        "retryCount": retry,
        "graphStatus": status,
        "compilerErrorTrace": trace,
        "currentTask": {
            "id": "22222222-2222-2222-2222-222222222222",
            "title": title,
            "description": title,
            "targetFiles": ["src/feature.ts"],
        },
    }


def scenario_route() -> None:
    log.info("[route] compile a deterministic prompt and pick a model tier")
    view = validate_state(_state("Add refund confirmation dialog")).view
    with patch("knowledge.prompt_compiler.kb.read", lambda **k: SimpleNamespace(items=[], found=False)):
        compiled = compile_prompt(view, "developer")
    with patch("knowledge.router.guarded_route.check_budget", return_value=BudgetStatus(1.0, 10.0, 9.0, "ok")), \
         patch("knowledge.router.guarded_route.detect_runaway", return_value=[]), \
         patch.object(guarded_route.__globals__["_router"], "route", return_value=RouteDecision("small", 0.12, "standard task", "developer")):
        decision = guarded_route(SESSION, "add refund dialog", "developer")
    log.info("  prefix hash : %s", compiled.prefix_hash[:16])
    log.info("  tokens      : %s", compiled.tokens_by_section)
    log.info("  decision    : model=%s p_hard=%.2f reason=%s", decision.model, decision.p_hard, decision.reason)


def scenario_guard() -> None:
    log.info("[guard] reject invented symbols before code is written")
    with patch.object(symbols, "_fetch_symbols", return_value={"RefundModal": 1, "formatRefund": 2}), \
         patch.object(symbols, "_record_guard", lambda *a, **k: None):
        good = check_symbols('import { RefundModal } from "./ui/refunds";', "ts")
        bad = check_symbols('import { RefundModl } from "./ui/refunds";\nformatRefund(total);', "ts")
    log.info("  valid code  : ok=%s", good.ok)
    log.info("  invented    : ok=%s unknown=%s", bad.ok, [(u.symbol, u.suggestion) for u in bad.unknown])
    log.info("  arity       : %s", [(m.symbol, m.expected, m.got) for m in bad.arity_mismatches])


def scenario_escalate() -> None:
    log.info("[escalate] stop the loop and package the failure for a human")
    trace = "TypeError: bad total /app/src/a.ts:10:5\n    at run (node:internal/x)"
    view = validate_state(_state("Add refund dialog", retry=3, status="BLOCKED", trace=trace)).view
    with patch("knowledge.escalation.check_budget", return_value=BudgetStatus(9.0, 10.0, 1.0, "warn")), \
         patch("knowledge.escalation.cost_by_node", return_value={"developer": 9.0}), \
         patch("knowledge.kb.read", lambda **k: SimpleNamespace(items=[], found=False)):
        packet = build_packet(view, "retries_exhausted", SESSION)
    log.info("  signature   : %s", packet["error_signature"][:16])
    log.info("  next steps  : %s", packet["suggested_next_steps"][0])
    log.info("  slack text  : %s", to_slack_payload(packet)["text"])
    log.info("  notify sent : %s", notify(packet, send=False))


def scenario_learning() -> None:
    log.info("[learning] turn outcomes into labels, a scorecard and a replay")
    from knowledge.router.outcomes import label_outcome, outcome_stats
    from knowledge.metering import scorecard

    rows = [
        {"model": "small", "final_state": "pass"},
        {"model": "small", "final_state": "fail"},
        {"model": "large", "final_state": "pass"},
    ]
    log.info("  labels      : %s", [label_outcome(row) for row in rows])
    log.info("  stats       : %s", outcome_stats(rows))
    with patch.object(scorecard, "usage_summary", lambda s: {"total_usd": 1.0, "baseline_all_large_usd": 4.0, "saved_usd": 3.0, "saved_pct": 75.0, "alerts": []}), \
         patch.object(scorecard, "check_budget", lambda s: SimpleNamespace(state="ok", remaining_usd=9.0)), \
         patch.object(scorecard, "fetch_outcomes", lambda **k: rows), \
         patch.object(scorecard, "_scalar", side_effect=[4, 1, 0]):
        card = scorecard.build_scorecard(SESSION)
    log.info("  scorecard   : grade=%s score=%s guards=%s", card["grade"], card["score"], card["guards"])


SCENARIOS = {
    "route": scenario_route,
    "guard": scenario_guard,
    "escalate": scenario_escalate,
    "learning": scenario_learning,
}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(description="Offline knowledge-layer demo.")
    parser.add_argument("--scenario", choices=["all", *SCENARIOS], default="all")
    args = parser.parse_args()
    chosen = SCENARIOS if args.scenario == "all" else {args.scenario: SCENARIOS[args.scenario]}
    for run in chosen.values():
        try:
            run()
        except Exception as exc:
            log.error("scenario failed: %s", exc)
            return 1
    log.info("demo complete: %d scenario(s)", len(chosen))
    return 0


if __name__ == "__main__":
    sys.exit(main())
