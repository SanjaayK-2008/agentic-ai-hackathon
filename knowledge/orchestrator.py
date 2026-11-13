"""Deterministic agentic SDLC pipeline built on the knowledge layer."""
from __future__ import annotations

import logging
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from knowledge.adapter import build_node_inputs
from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.contracts import UsageRecord
from knowledge.escalation import build_packet, save_packet
from knowledge.events import log_event
from knowledge.guards.symbols import check_symbols
from knowledge.metering.pricing import cost_usd
from knowledge.metering.tracker import record_usage
from knowledge.router.outcomes import record_outcome
from knowledge.state import NodeView, validate_state

logger = logging.getLogger("knowledge.orchestrator")

NODE_FLOW = ("pm", "architect", "developer", "qa", "security", "devops")
CODE_NODES = {"developer", "qa"}
MAX_RETRIES = 3
_EXPORT = re.compile(r"export\s+(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)")

_SESSIONS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pascal(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text)[:4]
    return "".join(word.capitalize() for word in words) or "Feature"


def _kebab(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text.lower())[:6]
    return "-".join(words) or "feature"


def _deliverable(node: str, ticket: str, hallucinate: bool) -> tuple[str, str]:
    name = _pascal(ticket)
    summary = ticket.strip() or "Untitled ticket"
    if node == "pm":
        return "docs/plan.md", f"# Plan: {summary}\n\n1. Clarify acceptance criteria.\n2. Ship the smallest change.\n3. Verify with tests.\n"
    if node == "architect":
        return "docs/architecture.md", f"# Architecture: {summary}\n\n- Feature module: `src/feature.ts`\n- Test module: `src/feature.test.ts`\n- Guards: symbol check, budget check, escalation.\n"
    if node == "developer":
        if hallucinate:
            return (
                "src/feature.ts",
                'import { missingHelper } from "./helpers";\n\n'
                f"export function run{name}(input: string): string {{\n"
                "  return missingHelper(input);\n}\n",
            )
        return (
            "src/feature.ts",
            f"export function run{name}(input: string): string {{\n"
            "  return input.toUpperCase();\n}\n",
        )
    if node == "qa":
        if hallucinate:
            return (
                "src/feature.test.ts",
                'import { run' + name + ', assert' + name + ' } from "./feature";\n\n'
                f'const value = run{name}("ok");\n'
                f"assert{name}(value);\n",
            )
        return (
            "src/feature.test.ts",
            'import { run' + name + ' } from "./feature";\n\n'
            f'const value = run{name}("ok");\n',
        )
    if node == "security":
        return "docs/security.md", f"# Security review: {summary}\n\n- No secrets in generated files.\n- Internal imports only.\n"
    return "docs/deploy.md", f"# Deploy: {summary}\n\n- Build, test, ship.\n- Rollback by reverting the feature commit.\n"


def _index_code(index: dict[str, int | None], content: str) -> None:
    for match in _EXPORT.finditer(content):
        inner = match.group(2).strip()
        arity = 0 if not inner else len([part for part in inner.split(",") if part.strip()])
        index[match.group(1)] = arity


def _guard_trace(symbol: str, suggestion: str | None) -> str:
    hint = f" (did you mean {suggestion}?)" if suggestion else ""
    return f"SymbolGuardError: unknown symbol '{symbol}'{hint}"


def _write(path: str, content: str, workspace: str | None) -> None:
    if not workspace:
        return
    target = Path(workspace) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")


def _state_for(
    session_id: str,
    ticket: str,
    node: str,
    path: str,
    attempts: int,
    trace: str | None,
    status: str,
    workspace: str | None = None,
) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "ticket_id": f"T-{_kebab(ticket)[:24]}",
        "original_prompt": ticket,
        "workspace_dir": workspace or ".",
        "current_task": {
            "id": str(uuid.uuid4()),
            "title": ticket,
            "description": f"{node} deliverable",
            "target_files": [path] if path else [],
        },
        "retry_count": attempts,
        "compiler_error_trace": trace,
        "graph_status": status,
        "last_exit_code": 1 if trace else 0,
    }


def _escalate(state: dict[str, Any], reason: str, session_id: str, node: str, attempts: int) -> dict[str, Any]:
    check = validate_state(state)
    view = check.view or NodeView(session_id=session_id, ticket_id=state.get("ticket_id", ""), graph_status="BLOCKED", retry_count=attempts)
    packet = build_packet(view, reason, session_id)
    saved = save_packet(packet)
    record_outcome(
        session_id,
        node,
        str(state.get("current_task", {}).get("title", "")),
        "",
        1.0,
        "escalated",
        ticket_id=str(state.get("ticket_id", "")),
        retries=attempts,
    )
    log_event(session_id, "escalate", {"node": node, "reason": reason, "packet_id": packet["packet_id"], "saved": saved})
    logger.warning("escalated node=%s reason=%s packet=%s", node, reason, packet["packet_id"])
    return {
        "node": node,
        "status": "escalated",
        "attempts": attempts,
        "escalation": {
            "packet_id": packet["packet_id"],
            "reason": packet["reason"],
            "saved": saved,
            "next_steps": packet["suggested_next_steps"],
        },
    }


def _run_node(
    node: str,
    ticket: str,
    session_id: str,
    index: dict[str, int | None],
    inject_hallucination: bool,
    inject_failure: bool,
    workspace: str | None,
) -> dict[str, Any]:
    attempts = 0
    trace: str | None = None
    path = ""

    while attempts < MAX_RETRIES:
        state = _state_for(session_id, ticket, node, path, attempts, trace, "CODING", workspace)
        inputs = build_node_inputs(state, node)
        model = inputs.get("model") or LARGE_MODEL
        if attempts >= 1:
            model = LARGE_MODEL
        budget = inputs.get("budget_state") or {}
        if budget.get("state") == "exceeded":
            return _escalate(state, "budget_exceeded", session_id, node, attempts)
        if inputs.get("escalation_hint"):
            return _escalate(state, "retries_exhausted", session_id, node, attempts)

        hallucinate = (node == "qa" and inject_hallucination and attempts == 0) or (
            node == "developer" and inject_failure
        ) or (node == "developer" and inject_hallucination and attempts == 0)
        path, content = _deliverable(node, ticket, hallucinate)
        guard_ok = True
        if node in CODE_NODES:
            report = check_symbols(content, "ts", path, session_id, node, index=index, workspace=workspace)
            guard_ok = report.ok
            if not report.ok:
                first = report.unknown[0] if report.unknown else None
                trace = _guard_trace(first.symbol, first.suggestion) if first else "GuardError: code rejected"
                attempts += 1
                log_event(session_id, "guard", {"node": node, "ok": False, "attempt": attempts, "trace": trace})
                continue
            _index_code(index, content)

        _write(path, content, workspace)
        prompt = inputs.get("prompt") or ""
        tokens_in = max(50, len(prompt) // 4)
        tokens_out = max(20, len(content) // 4)
        cost = cost_usd(model, tokens_in, tokens_out)
        baseline = cost_usd(LARGE_MODEL, tokens_in, tokens_out)
        record_usage(
            UsageRecord(
                session_id=session_id,
                ticket_id=str(state.get("ticket_id", "")),
                node=node,
                model=model,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                latency_ms=1.0,
                retry_count=attempts,
                p_hard=float(inputs.get("p_hard") or 0.0),
            )
        )
        record_outcome(
            session_id,
            node,
            ticket,
            model,
            float(inputs.get("p_hard") or 0.0),
            "pass",
            ticket_id=str(state.get("ticket_id", "")),
            retries=attempts,
            cost_usd=cost,
        )
        log_event(session_id, "node", {"node": node, "model": model, "attempts": attempts, "file": path, "cost_usd": cost})
        return {
            "node": node,
            "status": "pass",
            "model": model,
            "p_hard": float(inputs.get("p_hard") or 0.0),
            "reason": "retry escalated to large" if attempts >= 1 else "routed",
            "file": path,
            "attempts": attempts,
            "guard_ok": guard_ok,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": round(cost, 6),
            "baseline_usd": round(baseline, 6),
            "state_ok": bool(inputs.get("state_ok")),
        }

    state = _state_for(session_id, ticket, node, path, attempts, trace, "BLOCKED", workspace)
    return _escalate(state, "retries_exhausted", session_id, node, attempts)


def _new_report(ticket: str, session_id: str) -> dict[str, Any]:
    return {
        "session_id": session_id,
        "ticket": ticket,
        "status": "running",
        "nodes": [],
        "model_calls": {"large": 0, "small": 0},
        "tokens": {"input": 0, "output": 0},
        "cost": {"spent_usd": 0.0, "baseline_usd": 0.0, "saved_usd": 0.0, "saved_pct": 0.0},
        "escalation": None,
        "started_at": _now(),
        "finished_at": None,
    }


def _accumulate(report: dict[str, Any], result: dict[str, Any]) -> None:
    report["nodes"].append(result)
    if result.get("status") != "pass":
        return
    tier = "small" if result["model"] == SMALL_MODEL else "large"
    report["model_calls"][tier] += 1
    report["tokens"]["input"] += result["tokens_in"]
    report["tokens"]["output"] += result["tokens_out"]
    report["cost"]["spent_usd"] = round(report["cost"]["spent_usd"] + result["cost_usd"], 6)
    report["cost"]["baseline_usd"] = round(report["cost"]["baseline_usd"] + result["baseline_usd"], 6)


def _finalize_cost(report: dict[str, Any]) -> None:
    spent = report["cost"]["spent_usd"]
    baseline = report["cost"]["baseline_usd"]
    report["cost"]["saved_usd"] = round(max(0.0, baseline - spent), 6)
    report["cost"]["saved_pct"] = round((report["cost"]["saved_usd"] / baseline) * 100.0, 2) if baseline else 0.0


def run_pipeline(
    ticket: str,
    session_id: str | None = None,
    workspace: str | None = None,
    inject_hallucination: bool = False,
    inject_failure: bool = False,
) -> dict[str, Any]:
    """Run the deterministic SDLC pipeline; never raises."""
    ticket = (ticket or "").strip() or "Untitled ticket"
    session_id = session_id or str(uuid.uuid4())
    report = _new_report(ticket, session_id)
    index: dict[str, int | None] = {}
    try:
        for node in NODE_FLOW:
            result = _run_node(
                node, ticket, session_id, index, inject_hallucination, inject_failure, workspace
            )
            _accumulate(report, result)
            if result.get("status") == "escalated":
                report["status"] = "escalated"
                report["escalation"] = result["escalation"]
                break
        else:
            report["status"] = "done"
    except Exception as exc:
        logger.exception("pipeline failed")
        report["status"] = "error"
        report["error"] = str(exc)
    _finalize_cost(report)
    report["finished_at"] = _now()
    with _LOCK:
        _SESSIONS[session_id] = report
    log_event(session_id, "pipeline", {"status": report["status"], "nodes": len(report["nodes"])})
    return report


def get_run(session_id: str) -> dict[str, Any] | None:
    with _LOCK:
        return _SESSIONS.get(session_id)


def list_runs(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        runs = list(_SESSIONS.values())
    return sorted(runs, key=lambda run: run.get("started_at", ""), reverse=True)[:limit]
