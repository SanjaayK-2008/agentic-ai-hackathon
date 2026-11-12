import logging

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.contracts import RouteDecision
from knowledge.metering.budget import check_budget
from knowledge.metering.tracker import detect_runaway
from knowledge.router.router import DifficultyRouter

logger = logging.getLogger("knowledge.guarded_route")
_router = DifficultyRouter()
CRITICAL_NODES = {"pm", "architect", "security"}

# module-level dict: session_id -> last_error_signature
_last_error_sig: dict = {}


def guarded_route(
    session_id: str,
    task_text: str,
    node: str,
    num_files: int = 1,
    has_new_api: bool = False,
    retry_count: int = 0,
    last_error_signature: str = "",
) -> RouteDecision:
    node_clean = (node or "developer").strip().lower()

    # Retry-aware escalation
    stored_sig = _last_error_sig.get(session_id, "")
    if last_error_signature and last_error_signature == stored_sig and retry_count >= 1:
        _last_error_sig[session_id] = last_error_signature
        return RouteDecision(
            model=None,
            p_hard=1.0,
            reason="repeated failure - escalate to human [repeated_failure]",
            node=node_clean,
        )
    _last_error_sig[session_id] = last_error_signature

    if retry_count >= 3:
        return RouteDecision(
            model=None,
            p_hard=1.0,
            reason="repeated failure - escalate to human [retries_exhausted]",
            node=node_clean,
        )

    b_status = check_budget(session_id)

    # State: exceeded
    if b_status.state == "exceeded":
        return RouteDecision(
            model=None,
            p_hard=1.0,
            reason="budget exceeded - escalate to human [budget_exceeded]",
            node=node_clean,
        )

    # Runaway check
    runaway_alerts = detect_runaway(session_id)
    if runaway_alerts:
        logger.warning("Runaway detected for session %s: %s", session_id, runaway_alerts)
        return RouteDecision(
            model=None,
            p_hard=1.0,
            reason="runaway detected - escalate to human",
            node=node_clean,
        )

    decision = _router.route(task_text, node=node_clean, num_files=num_files, has_new_api=has_new_api)

    # Retry-aware: small model failed twice -> use large model
    if retry_count >= 2 and decision.model == SMALL_MODEL:
        decision = RouteDecision(
            model=LARGE_MODEL,
            p_hard=decision.p_hard,
            reason="small model failed twice",
            node=node_clean,
        )

    # State: warn
    if b_status.state == "warn":
        if node_clean in CRITICAL_NODES:
            return decision
        else:
            return RouteDecision(
                model=SMALL_MODEL,
                p_hard=decision.p_hard,
                reason="budget warning: downgraded to small model",
                node=node_clean,
            )

    return decision
