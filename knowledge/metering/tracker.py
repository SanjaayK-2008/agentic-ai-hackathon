import asyncio
import datetime
import functools
import logging
import time
from typing import Any, Callable, Dict, Optional

from knowledge.config import LARGE_MODEL
from knowledge.contracts import UsageRecord
from knowledge.db import get_conn
from knowledge.metering.pricing import cost_usd, get_pricing_status

logger = logging.getLogger("knowledge.tracker")


def _ensure_usage_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_usage (
                id SERIAL PRIMARY KEY,
                session_id TEXT NOT NULL,
                ticket_id TEXT,
                node TEXT NOT NULL,
                model TEXT NOT NULL,
                input_tokens INT NOT NULL,
                output_tokens INT NOT NULL,
                latency_ms FLOAT NOT NULL,
                retry_count INT DEFAULT 0,
                p_hard FLOAT DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
    conn.commit()


def record_usage(rec: UsageRecord) -> None:
    try:
        with get_conn() as conn:
            _ensure_usage_table(conn)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO llm_usage (session_id, ticket_id, node, model, input_tokens, output_tokens, latency_ms, retry_count, p_hard)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (rec.session_id, rec.ticket_id, rec.node, rec.model, rec.input_tokens, rec.output_tokens, rec.latency_ms, rec.retry_count, rec.p_hard),
                )
            conn.commit()
    except Exception as exc:
        logger.warning("Failed recording usage to DB (%s); continuing execution", exc)


def track_node(node: str) -> Callable:
    def decorator(fn: Callable) -> Callable:
        if asyncio.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def async_wrapper(*args, **kwargs):
                t0 = time.perf_counter()
                result, usage = await fn(*args, **kwargs)
                lat = (time.perf_counter() - t0) * 1000.0
                _process_tracking(node, usage, lat, kwargs)
                return result, usage
            return async_wrapper
        else:
            @functools.wraps(fn)
            def sync_wrapper(*args, **kwargs):
                t0 = time.perf_counter()
                result, usage = fn(*args, **kwargs)
                lat = (time.perf_counter() - t0) * 1000.0
                _process_tracking(node, usage, lat, kwargs)
                return result, usage
            return sync_wrapper
    return decorator


def _process_tracking(node: str, usage: Any, latency_ms: float, kwargs: Dict[str, Any]) -> None:
    in_tok = usage.get("input_tokens") or len(str(usage.get("prompt", ""))) // 4 or 0
    out_tok = usage.get("output_tokens") or len(str(usage.get("completion", ""))) // 4 or 0
    rec = UsageRecord(
        session_id=str(kwargs.get("session_id", "default_session")),
        ticket_id=str(kwargs.get("ticket_id", "")),
        node=node,
        model=str(usage.get("model", "unknown")),
        input_tokens=int(in_tok),
        output_tokens=int(out_tok),
        latency_ms=float(latency_ms),
        retry_count=int(kwargs.get("retry_count", 0)),
        p_hard=float(kwargs.get("p_hard", 0.0)),
    )
    record_usage(rec)


def get_session_rows(session_id: str) -> list:
    try:
        with get_conn() as conn:
            _ensure_usage_table(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT node, model, input_tokens, output_tokens, latency_ms, p_hard FROM llm_usage WHERE session_id = %s;", (session_id,))
                return cur.fetchall()
    except Exception as exc:
        logger.warning("Error fetching session usage (%s)", exc)
        return []


def get_session_rows_timed(session_id: str) -> list:
    try:
        with get_conn() as conn:
            _ensure_usage_table(conn)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT node, model, input_tokens, output_tokens, latency_ms, p_hard, created_at FROM llm_usage WHERE session_id = %s;",
                    (session_id,),
                )
                return cur.fetchall()
    except Exception as exc:
        logger.warning("Error fetching timed session usage (%s)", exc)
        return []


def cost_by_node(session_id: str) -> Dict[str, float]:
    rows = get_session_rows(session_id)
    costs: Dict[str, float] = {}
    for node, model, in_tok, out_tok, _, _ in rows:
        costs[node] = costs.get(node, 0.0) + cost_usd(model, in_tok, out_tok)
    return {k: round(v, 4) for k, v in costs.items()}


def total_cost(session_id: str) -> float:
    return round(sum(cost_by_node(session_id).values()), 4)


def baseline_all_large_cost(session_id: str) -> float:
    rows = get_session_rows(session_id)
    total = sum(cost_usd(LARGE_MODEL, in_tok, out_tok) for _, _, in_tok, out_tok, _, _ in rows)
    return round(total, 4)


def savings(session_id: str) -> Dict[str, Any]:
    actual = total_cost(session_id)
    baseline = baseline_all_large_cost(session_id)
    saved_usd = max(0.0, baseline - actual)
    saved_pct = round((saved_usd / max(0.0001, baseline)) * 100.0, 2)
    return {"saved_usd": round(saved_usd, 4), "saved_pct": saved_pct, "pricing_verified": get_pricing_status()}


def detect_runaway(session_id: str, window_s: float = 60, max_calls: int = 8, max_tokens: int = 60000) -> list:
    try:
        rows = get_session_rows_timed(session_id)
        now = datetime.datetime.now(datetime.timezone.utc)
        cutoff = now - datetime.timedelta(seconds=window_s)

        def _ts(value):
            if value is None:
                return None
            if isinstance(value, str):
                value = datetime.datetime.fromisoformat(value)
            if value.tzinfo is None:
                value = value.replace(tzinfo=datetime.timezone.utc)
            return value

        recent = [r for r in rows if _ts(r[6]) is not None and _ts(r[6]) >= cutoff]
        alerts = []
        count = len(recent)
        total_tokens = sum((r[2] or 0) + (r[3] or 0) for r in recent)
        if count >= max_calls:
            alerts.append({"type": "burst", "node": "all", "detail": f"{count} calls in {window_s}s"})
        if total_tokens >= max_tokens:
            alerts.append({"type": "token_spike", "node": "all", "detail": f"{total_tokens} tokens in {window_s}s"})
        return alerts
    except Exception as exc:
        logger.warning("Error in detect_runaway (%s)", exc)
        return []


def usage_summary(session_id: str) -> Dict[str, Any]:
    rows = get_session_rows(session_id)
    by_node = {}
    for node, model, in_tok, out_tok, lat, p_hard in rows:
        if node not in by_node:
            by_node[node] = {"calls": 0, "tokens_in": 0, "tokens_out": 0, "usd": 0.0, "p_hards": [], "model": model}
        by_node[node]["calls"] += 1
        by_node[node]["tokens_in"] += in_tok
        by_node[node]["tokens_out"] += out_tok
        by_node[node]["usd"] += cost_usd(model, in_tok, out_tok)
        by_node[node]["p_hards"].append(p_hard)

    node_list = []
    for k, v in by_node.items():
        node_list.append({
            "node": k, "model": v["model"], "calls": v["calls"],
            "tokens_in": v["tokens_in"], "tokens_out": v["tokens_out"],
            "usd": round(v["usd"], 4),
            "avg_p_hard": round(sum(v["p_hards"]) / max(1, len(v["p_hards"])), 2),
        })

    s = savings(session_id)
    return {
        "session_id": session_id,
        "total_usd": total_cost(session_id),
        "baseline_all_large_usd": baseline_all_large_cost(session_id),
        "saved_usd": s["saved_usd"],
        "saved_pct": s["saved_pct"],
        "pricing_verified": s["pricing_verified"],
        "by_node": node_list,
        "alerts": detect_runaway(session_id),
    }
