"""Offline acceptance checks for the knowledge layer. Exit 0 only if all pass."""
import logging
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from knowledge.adapter import build_node_inputs  # noqa: E402
from knowledge.contracts import BudgetStatus, RouteDecision  # noqa: E402
from knowledge.escalation import MAX_PACKET_BYTES, build_packet, notify  # noqa: E402
from knowledge.events import log_event, redact  # noqa: E402
from knowledge.guards import symbols  # noqa: E402
from knowledge.guards.symbols import check_symbols  # noqa: E402
from knowledge.kb.store import write as kb_store_write  # noqa: E402
from knowledge.lessons import error_signature  # noqa: E402
from knowledge.metering import scorecard  # noqa: E402
from knowledge.prompt_compiler import compile_prompt  # noqa: E402
from knowledge.replay import replay_session  # noqa: E402
from knowledge.router import outcomes  # noqa: E402
from knowledge.router.guarded_route import guarded_route  # noqa: E402
from knowledge.router.retrain import should_retrain  # noqa: E402
from knowledge.state import validate_state  # noqa: E402
from knowledge.trace import prune_trace  # noqa: E402

log = logging.getLogger("final_check")

STATE = {
    "ticketId": "T-100",
    "sessionId": "11111111-1111-1111-1111-111111111111",
    "originalPrompt": "add refunds",
    "workspaceDir": "/tmp/ws",
    "graphStatus": "CODING",
    "compilerErrorTrace": "TypeError: bad total /app/src/a.ts:10:5\n    at run (node:internal/x)",
    "currentTask": {
        "id": "22222222-2222-2222-2222-222222222222",
        "title": "Add refunds",
        "description": "refund flow",
        "targetFiles": ["src/refunds.ts"],
    },
}
RESULTS = []


def _check(name, fn):
    try:
        fn()
        RESULTS.append((name, True, ""))
        log.info("PASS %s", name)
    except Exception as exc:
        RESULTS.append((name, False, str(exc)))
        log.error("FAIL %s: %s", name, exc)


def _state_contract():
    check = validate_state(STATE)
    assert check.ok and check.view.task_title == "Add refunds"
    assert validate_state({**STATE, "retryCount": 4}).ok is False


def _prompt_compiler():
    view = validate_state(STATE).view
    first = compile_prompt(view, "developer")
    second = compile_prompt(view, "developer")
    assert first.prefix_hash == second.prefix_hash
    assert "CodeDelta" in first.text
    tiny = compile_prompt(view, "developer", budget_tokens=50)
    assert tiny.text


def _trace_and_redact():
    pruned = prune_trace("Error\n    at x (node:internal/run)\n    at /app/x.js")
    assert "node:internal" not in pruned
    text = redact("api_key=ABC123\nAuthorization: Bearer TOK")
    assert "ABC123" not in text and "TOK" not in text


def _symbol_guard():
    with patch.object(symbols, "_fetch_symbols", return_value={"RefundModal": 1}), \
         patch.object(symbols, "_record_guard", lambda *a, **k: None):
        bad = check_symbols('import { RefundModl } from "./ui/x";', "ts")
    assert bad.ok is False and bad.unknown[0].suggestion == "RefundModal"
    with patch.object(symbols, "_fetch_symbols", side_effect=RuntimeError("db")):
        assert check_symbols("x", "ts").ok is True


def _routing():
    with patch("knowledge.router.guarded_route.check_budget", return_value=BudgetStatus(1.0, 10.0, 9.0, "ok")), \
         patch("knowledge.router.guarded_route.detect_runaway", return_value=[]), \
         patch.object(guarded_route.__globals__["_router"], "route", return_value=RouteDecision("small", 0.1, "easy", "developer")):
        assert guarded_route("s", "task", "developer").model == "small"
    with patch("knowledge.router.guarded_route.check_budget", return_value=BudgetStatus(12.0, 10.0, 0.0, "exceeded")):
        assert guarded_route("s", "task", "developer").model is None


def _escalation():
    view = validate_state({**STATE, "retryCount": 3, "graphStatus": "BLOCKED"}).view
    with patch("knowledge.escalation.check_budget", return_value=BudgetStatus(1.0, 10.0, 9.0, "ok")), \
         patch("knowledge.escalation.cost_by_node", return_value={"developer": 1.0}), \
         patch("knowledge.kb.read", lambda **k: SimpleNamespace(items=[], found=False)):
        packet = build_packet(view, "retries_exhausted", "s")
    assert packet["suggested_next_steps"]
    assert len(str(packet)) < MAX_PACKET_BYTES
    assert notify(packet, send=False) is False


def _learning():
    assert error_signature("") == ""
    assert should_retrain([{"label": "easy"}, {"label": "hard"}], min_rows=2)["retrain"] is True
    offline = lambda: (_ for _ in ()).throw(RuntimeError("offline"))
    with patch.object(outcomes, "_connect", offline):
        assert outcomes.record_outcome("s", "developer", "x", "small", 0.1, "pass") is False
    assert kb_store_write("lesson", "k", "v", actor="llm") is False


def _observability():
    with patch.object(scorecard, "usage_summary", side_effect=RuntimeError("offline")):
        assert scorecard.build_scorecard("s")["grade"] == "D"
    offline = lambda: (_ for _ in ()).throw(RuntimeError("offline"))
    with patch("knowledge.replay._connect", offline), patch("knowledge.replay.fetch_outcomes", lambda **k: []):
        result = replay_session("s")
    assert result["events"] == [] and result["summary"]["event_count"] == 0


def _adapter_degraded():
    with patch("knowledge.adapter.assemble_context", side_effect=RuntimeError("offline")):
        result = build_node_inputs(STATE, "developer")
    # Retrieval failure empties context but must not discard routing or prompt.
    assert result["context"] == "" and result["prompt"]
    assert result["state_ok"] is True and result["model"]
    log_event("s", "final_check", {"ok": True})


def _files():
    required = [
        ROOT / "knowledge" / "prompts" / "system_rules.txt",
        ROOT / "knowledge" / "migrations" / "004_innovations.sql",
        ROOT / "knowledge" / "migrations" / "005_kb_items.sql",
        ROOT / "docs" / "knowledge_api_contract.md",
    ]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    assert not missing, f"missing {missing}"


def _db_status() -> str:
    try:
        from knowledge.db import get_conn

        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM kb_items")
                cur.fetchone()
        return "online"
    except Exception as exc:
        return f"offline ({exc.__class__.__name__})"


def main() -> int:
    logging.basicConfig(level=logging.ERROR, format="%(message)s", stream=sys.stdout)
    log.setLevel(logging.INFO)
    _check("files present", _files)
    _check("state contract", _state_contract)
    _check("prompt compiler", _prompt_compiler)
    _check("trace prune + redaction", _trace_and_redact)
    _check("symbol guard", _symbol_guard)
    _check("guarded routing", _routing)
    _check("escalation packet", _escalation)
    _check("outcomes + kb governance", _learning)
    _check("scorecard + replay", _observability)
    _check("adapter degradation", _adapter_degraded)
    log.info("database: %s", _db_status())
    failed = [name for name, ok, _ in RESULTS if not ok]
    log.info("%d/%d checks passed", len(RESULTS) - len(failed), len(RESULTS))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
