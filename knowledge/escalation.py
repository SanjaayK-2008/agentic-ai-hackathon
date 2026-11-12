"""Escalation packets: build, persist and notify without LLM calls."""
from __future__ import annotations

import json
import logging
import urllib.request
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from knowledge import config, kb
from knowledge.events import log_event, redact
from knowledge.lessons import error_signature, lookup_lessons
from knowledge.metering.budget import check_budget
from knowledge.metering.tracker import cost_by_node
from knowledge.state import NodeView
from knowledge.trace import prune_trace

logger = logging.getLogger(__name__)

REASONS = {
    "retries_exhausted",
    "budget_exceeded",
    "repeated_failure",
    "guard_blocked",
    "degraded_dependencies",
}
MAX_PACKET_BYTES = 16 * 1024
CONTRACT_KINDS = ["ui", "style", "api", "code", "prd"]

NEXT_STEPS = {
    "retries_exhausted": [
        "Hand the ticket to a human with the failing diff.",
        "Add a regression test for the failing path before retrying.",
        "Split the task into smaller deltas and retry once.",
    ],
    "budget_exceeded": [
        "Raise the session budget or start a fresh session.",
        "Route remaining nodes to the small model.",
        "Summarise progress and hand off the rest.",
    ],
    "repeated_failure": [
        "Change strategy: request a minimal reproduction.",
        "Escalate the missing contract to the architect.",
        "Freeze the failing file and inspect the last trace.",
    ],
    "guard_blocked": [
        "Replace invented symbols with symbols from the index.",
        "Re-run the symbol index for newly added files.",
        "Ask a human to confirm the intended API surface.",
    ],
    "degraded_dependencies": [
        "Check database and model availability.",
        "Retry once dependencies recover.",
        "Continue degraded with cached contracts only.",
    ],
}


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _redact_tree(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {str(key): _redact_tree(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_tree(item) for item in value]
    return value


def _size(packet: dict[str, Any]) -> int:
    return len(json.dumps(packet, default=str, ensure_ascii=False).encode("utf-8"))


def _sources(view: NodeView) -> list[str]:
    query = " ".join(part for part in (view.task_title, view.task_description) if part).strip()
    if not query:
        return []
    try:
        return [f"{item.kind}/{item.key}" for item in kb.read(query=query, kinds=CONTRACT_KINDS).items[:5]]
    except Exception:
        return []


def _lessons_tried(trace: str) -> list[dict[str, Any]]:
    try:
        return [
            {"signature": str(row.get("signature", "")), "fix": str(row.get("fix", ""))}
            for row in lookup_lessons(trace)
        ]
    except Exception:
        return []


def _cost(session_id: str) -> dict[str, Any]:
    try:
        status = check_budget(session_id)
        spent, limit = status.spent_usd, status.limit_usd
    except Exception:
        spent, limit = 0.0, config.SESSION_BUDGET_USD
    try:
        by_node = cost_by_node(session_id)
    except Exception:
        by_node = {}
    return {"spent_usd": spent, "limit_usd": limit, "by_node": by_node}


def _minimal_packet(view: NodeView, reason: str, session_id: str) -> dict[str, Any]:
    return {
        "packet_id": str(uuid4()),
        "ticket_id": view.ticket_id,
        "session_id": session_id,
        "reason": reason if reason in REASONS else "repeated_failure",
        "graph_status": view.graph_status,
        "retry_count": view.retry_count,
        "last_exit_code": view.last_exit_code,
        "error_signature": "",
        "pruned_error_tail": "",
        "files_touched": [],
        "cost": {"spent_usd": 0.0, "limit_usd": config.SESSION_BUDGET_USD, "by_node": {}},
        "retrieved_sources": [],
        "lessons_tried": [],
        "suggested_next_steps": NEXT_STEPS.get(reason, NEXT_STEPS["repeated_failure"]),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def build_packet(view: NodeView, reason: str, session_id: str) -> dict[str, Any]:
    """Assemble a bounded, redacted escalation packet; never raises."""
    try:
        reason_code = reason if reason in REASONS else "repeated_failure"
        trace = view.compiler_error_trace or ""
        tail_lines = prune_trace(trace).splitlines()[:40]
        packet = {
            "packet_id": str(uuid4()),
            "ticket_id": view.ticket_id,
            "session_id": session_id or view.session_id,
            "reason": reason_code,
            "graph_status": view.graph_status,
            "retry_count": view.retry_count,
            "last_exit_code": view.last_exit_code,
            "error_signature": error_signature(trace),
            "pruned_error_tail": "\n".join(tail_lines),
            "files_touched": list(view.target_files),
            "cost": _cost(session_id or view.session_id),
            "retrieved_sources": _sources(view),
            "lessons_tried": _lessons_tried(trace),
            "suggested_next_steps": list(NEXT_STEPS[reason_code]),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        packet = _redact_tree(packet)
        while _size(packet) > MAX_PACKET_BYTES and tail_lines:
            tail_lines = tail_lines[:-1]
            packet["pruned_error_tail"] = "\n".join(tail_lines)
        return packet
    except Exception as exc:
        logger.warning("build_packet failed: %s", exc)
        return _minimal_packet(view, reason, session_id)


def save_packet(packet: dict[str, Any], conn=None) -> bool:
    """Insert into dlq_packets, mirror status in kb, log event; never raises."""
    own_conn = conn is None
    try:
        payload = json.dumps(packet, default=str, ensure_ascii=False)
        if conn is None:
            conn = _connect()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO dlq_packets (packet_id, ticket_id, session_id, reason, payload, notified) "
                        "VALUES (%s, %s, %s, %s, %s::jsonb, false) "
                        "ON CONFLICT (packet_id) DO UPDATE SET payload = EXCLUDED.payload",
                        (
                            packet.get("packet_id"),
                            packet.get("ticket_id"),
                            packet.get("session_id"),
                            packet.get("reason"),
                            payload,
                        ),
                    )
        finally:
            if own_conn:
                try:
                    conn.close()
                except Exception:
                    pass
        try:
            summary = (
                f"{packet.get('reason')} ticket={packet.get('ticket_id')} "
                f"retries={packet.get('retry_count')}"
            )
            kb.write("status", f"escalation-{packet.get('packet_id')}", summary, actor="tool")
        except Exception as exc:
            logger.warning("escalation status write failed: %s", exc)
        log_event(
            str(packet.get("session_id") or "unknown"),
            "escalate",
            {
                "packet_id": packet.get("packet_id"),
                "reason": packet.get("reason"),
                "ticket_id": packet.get("ticket_id"),
            },
        )
        return True
    except Exception as exc:
        logger.warning("save_packet failed: %s", exc)
        return False


def to_slack_payload(packet: dict[str, Any]) -> dict[str, Any]:
    """Block Kit style payload; no network."""
    next_steps = "\n".join(f"• {step}" for step in packet.get("suggested_next_steps", []))
    cost = packet.get("cost") or {}
    return {
        "text": f"Escalation {packet.get('reason')} for {packet.get('ticket_id')}",
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": f"Escalation: {packet.get('reason')}"},
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Ticket:* {packet.get('ticket_id')}"},
                    {"type": "mrkdwn", "text": f"*Session:* {packet.get('session_id')}"},
                    {"type": "mrkdwn", "text": f"*Retries:* {packet.get('retry_count')}"},
                    {"type": "mrkdwn", "text": f"*Cost:* ${cost.get('spent_usd', 0)} / ${cost.get('limit_usd', 0)}"},
                ],
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*Suggested next steps*\n{next_steps}"},
            },
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"packet {packet.get('packet_id')} | status {packet.get('graph_status')} | "
                        f"exit {packet.get('last_exit_code')}",
                    }
                ],
            },
        ],
    }


def _mark_notified(packet_id: str) -> None:
    try:
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute("UPDATE dlq_packets SET notified = true WHERE packet_id = %s", (packet_id,))
    except Exception as exc:
        logger.warning("mark notified failed: %s", exc)


def notify(packet: dict[str, Any], send: bool = False) -> bool:
    """POST to Slack only when configured and send=True; never raises."""
    if not send or not config.SLACK_WEBHOOK_URL:
        return False
    packet_id = str(packet.get("packet_id") or "")
    if not packet_id:
        return False
    data = json.dumps(to_slack_payload(packet), default=str).encode("utf-8")
    for attempt in range(2):
        try:
            request = urllib.request.Request(
                config.SLACK_WEBHOOK_URL,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                response.read()
            _mark_notified(packet_id)
            log_event(
                str(packet.get("session_id") or "unknown"),
                "escalate_notified",
                {"packet_id": packet_id},
            )
            return True
        except Exception as exc:
            logger.warning("slack notify attempt %s failed: %s", attempt + 1, exc)
    return False


def list_packets(session_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Read escalation packets for a session; never raises."""
    try:
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT packet_id, ticket_id, reason, notified, created_at, payload "
                    "FROM dlq_packets WHERE session_id = %s ORDER BY created_at DESC LIMIT %s",
                    (session_id, limit),
                )
                return [
                    {
                        "packet_id": str(row[0]),
                        "ticket_id": row[1],
                        "reason": row[2],
                        "notified": bool(row[3]),
                        "created_at": str(row[4]),
                        "payload": row[5],
                    }
                    for row in cur.fetchall()
                ]
    except Exception as exc:
        logger.warning("list_packets failed: %s", exc)
        return []
