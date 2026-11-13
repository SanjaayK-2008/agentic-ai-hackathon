import copy
import logging
import re
from types import SimpleNamespace
from typing import Any, Dict

from knowledge.config import LARGE_MODEL, CONTEXT_USE_KB
from knowledge.context import PROJECT_KNOWLEDGE_MARKER, fetch_architectural_context
from knowledge.events import log_event
from knowledge.lessons import lookup_lessons
from knowledge.metering.budget import check_budget
from knowledge.prompt_compiler import compile_prompt
from knowledge.retrieve import assemble_context
from knowledge.router.guarded_route import guarded_route
from knowledge.state import validate_state

logger = logging.getLogger("knowledge.adapter")


def _prune_compiler_error(trace: str, max_lines: int = 40) -> str:
    if not trace:
        return ""
    lines = trace.splitlines()
    filtered = []
    for line in lines:
        # Strip internal framework / runtime stack noise
        if re.search(r"site-packages|node_modules|<frozen |internal/process|pyenv", line):
            continue
        filtered.append(line)
        if len(filtered) >= max_lines:
            break
    return "\n".join(filtered)


def build_node_inputs(state: Dict[str, Any], node: str) -> Dict[str, Any]:
    safe_default = {
        "context": "",
        "files": [],
        "model": LARGE_MODEL,
        "p_hard": 1.0,
        "budget_state": {"spent_usd": 0.0, "limit_usd": 10.0, "remaining_usd": 10.0, "state": "ok"},
        "status_summary": {"state": "unavailable", "errors": ["state unavailable"], "retry_count": 0},
        "degraded": True,
        "state_ok": False,
        "state_errors": ["state unavailable"],
        "prompt": "",
        "tokens_by_section": {},
        "lessons": [],
        "escalation_hint": None,
    }

    try:
        # Pure function: boundary validation runs on a deep copy, state is never mutated
        check = validate_state(copy.deepcopy(state or {}))
        view = check.view
        session_id = (view.session_id if view else "") or "default_session"

        if view is None or (not view.task_title and not view.task_description):
            b_status = check_budget(session_id)
            result = copy.deepcopy(safe_default)
            result["state_ok"] = check.ok
            result["state_errors"] = check.errors
            result["status_summary"] = {
                "state": "invalid",
                "errors": check.errors,
                "retry_count": 0,
            }
            result["degraded"] = not check.ok
            result["budget_state"] = {
                "spent_usd": b_status.spent_usd,
                "limit_usd": b_status.limit_usd,
                "remaining_usd": b_status.remaining_usd,
                "state": b_status.state,
            }
            return result

        title = view.task_title or ""
        desc = view.task_description or ""
        target_files = list(view.target_files)
        retry_count = view.retry_count
        error_trace = view.compiler_error_trace or ""

        query_text = f"{title}. {desc}".strip()
        if retry_count > 0 and error_trace:
            pruned_err = _prune_compiler_error(error_trace, max_lines=40)
            if pruned_err:
                query_text = f"{query_text}\nError Trace:\n{pruned_err}"

        # Code context is assembled deterministically from the live workspace.
        code_ctx = fetch_architectural_context(state, query_text)
        degraded = False
        c_res = SimpleNamespace(context="", files=[])

        # Project knowledge (PRD, UI, style, status) optionally comes from pgvector.
        if CONTEXT_USE_KB:
            try:
                c_res = assemble_context(query_text)
            except Exception as exc:
                logger.warning("project knowledge unavailable (%s); continuing with code context only", exc)
                degraded = True

        code_text = getattr(code_ctx, "text", "") or ""
        if code_text and c_res.context:
            context_text = f"{code_text}\n\n{PROJECT_KNOWLEDGE_MARKER}\n{c_res.context}"
        else:
            context_text = code_text or c_res.context
        context_files = list(c_res.files) if c_res.files else list(getattr(code_ctx, "files", []))

        # Route difficulty
        num_files = len(target_files) if target_files else 1
        has_new_api = any("api" in str(f).lower() or "route" in str(f).lower() for f in target_files)
        r_decision = guarded_route(session_id, query_text, node, num_files=num_files, has_new_api=has_new_api)
        b_status = check_budget(session_id)

        try:
            lesson_rows = lookup_lessons(error_trace) if retry_count > 0 else []
        except Exception as exc:
            logger.warning("lesson lookup failed (%s); continuing without lessons", exc)
            lesson_rows = []
            degraded = True
        compiled = compile_prompt(view, node, lessons=lesson_rows)
        degraded = degraded or not check.ok
        status_summary = {
            "state": "degraded" if degraded else "ok",
            "errors": check.errors,
            "retry_count": retry_count,
            "context_chars": len(context_text),
            "files": len(context_files),
        }
        escalation_hint = (
            "retries_exhausted" if retry_count > 3 or view.graph_status == "BLOCKED" else None
        )
        log_event(
            session_id,
            "node_inputs",
            {
                "node": node,
                "model": r_decision.model,
                "p_hard": round(float(r_decision.p_hard), 4),
                "files": context_files[:10],
                "prompt_tokens": sum(compiled.tokens_by_section.values()),
                "lessons": len(lesson_rows),
                "escalation_hint": escalation_hint,
                "code_context_tokens": getattr(code_ctx, "tokens", 0),
            },
        )

        return {
            "context": context_text,
            "files": context_files,
            "model": r_decision.model,
            "p_hard": r_decision.p_hard,
            "budget_state": {
                "spent_usd": b_status.spent_usd,
                "limit_usd": b_status.limit_usd,
                "remaining_usd": b_status.remaining_usd,
                "state": b_status.state,
            },
            "status_summary": status_summary,
            "degraded": degraded,
            "state_ok": check.ok,
            "state_errors": check.errors,
            "prompt": compiled.text,
            "tokens_by_section": compiled.tokens_by_section,
            "lessons": lesson_rows,
            "escalation_hint": escalation_hint,
        }

    except Exception as exc:
        logger.warning("build_node_inputs error (%s); returning safe defaults", exc)
        return copy.deepcopy(safe_default)
