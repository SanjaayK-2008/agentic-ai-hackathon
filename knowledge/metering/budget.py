import logging

from knowledge.config import SESSION_BUDGET_USD
from knowledge.contracts import BudgetStatus
from knowledge.metering.tracker import total_cost

logger = logging.getLogger("knowledge.budget")


def check_budget(session_id: str, limit_usd: float = SESSION_BUDGET_USD) -> BudgetStatus:
    spent = total_cost(session_id)
    rem = max(0.0, limit_usd - spent)

    if spent >= limit_usd:
        state = "exceeded"
    elif spent >= (0.80 * limit_usd):
        state = "warn"
    else:
        state = "ok"

    return BudgetStatus(
        spent_usd=round(spent, 4),
        limit_usd=round(limit_usd, 4),
        remaining_usd=round(rem, 4),
        state=state,
    )
