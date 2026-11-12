"""Deterministic prompt assembly from a NodeView."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, Field

from knowledge import config, kb
from knowledge.state import NodeView
from knowledge.trace import prune_trace

logger = logging.getLogger(__name__)

SECTION_SYSTEM = "SYSTEM RULES"
SECTION_TASK = "TASK"
SECTION_CONTRACTS = "REPOSITORY DESIGN CONTRACTS"
SECTION_STATUS = "PROJECT STATUS"
SECTION_FIXES = "KNOWN FIXES"
SECTION_ERROR = "LAST ERROR"

CONTRACT_KINDS = ["ui", "style", "api", "code", "prd"]
MAX_CONTRACT_ITEMS = 5
SYSTEM_RULES_PATH = Path(__file__).resolve().parent / "prompts" / "system_rules.txt"


class CompiledPrompt(BaseModel):
    text: str
    sections: dict[str, str] = Field(default_factory=dict)
    tokens_by_section: dict[str, int] = Field(default_factory=dict)
    dropped: list[str] = Field(default_factory=list)
    prefix_hash: str


def _system_rules() -> str:
    try:
        return SYSTEM_RULES_PATH.read_text(encoding="utf-8").strip() or "(no system rules)"
    except Exception as exc:
        logger.warning("system rules unavailable: %s", exc)
        return "(system rules unavailable)"


def _task_text(view: NodeView, node: str) -> str:
    lines = [f"node: {node}"]
    if view.task_title:
        lines.append(f"title: {view.task_title}")
    if view.task_description:
        lines.append(f"description: {view.task_description}")
    if view.target_files:
        lines.append("target_files: " + ", ".join(view.target_files))
    lines.append(f"retry: {view.retry_count}/3")
    return "\n".join(lines)


def _contract_items(view: NodeView) -> tuple[list[str], str | None]:
    query = " ".join(part for part in (view.task_title, view.task_description) if part).strip()
    if not query:
        return [], None
    try:
        result = kb.read(query=query, kinds=CONTRACT_KINDS)
        items = list(result.items)[:MAX_CONTRACT_ITEMS]
    except Exception as exc:
        logger.warning("contracts unavailable: %s", exc)
        return [], "REPOSITORY DESIGN CONTRACTS: kb unavailable"
    rendered = [
        f"// {getattr(item, 'kind', '')}/{getattr(item, 'key', '')} (v{getattr(item, 'version', 1)})\n"
        f"{getattr(item, 'content', '')}"
        for item in items
    ]
    return rendered, None if rendered else "REPOSITORY DESIGN CONTRACTS: no matches"


def _status_text() -> str:
    parts: list[str] = []
    for key in ("project", "current"):
        try:
            for item in kb.read(key=key, kinds=["status"]).items:
                parts.append(item.text() if hasattr(item, "text") else str(getattr(item, "content", "")))
        except Exception as exc:
            logger.warning("project status unavailable: %s", exc)
    return "\n\n".join(part for part in parts if part)


def _fixes_text(lessons: Iterable[Any] | None) -> str:
    rows: list[str] = []
    for index, lesson in enumerate(list(lessons or []), 1):
        if isinstance(lesson, dict):
            error = str(lesson.get("error") or lesson.get("signature") or "").strip()
            fix = str(lesson.get("fix") or "").strip()
            seen = lesson.get("times_seen")
            suffix = f" (seen {seen}x)" if seen else ""
            rows.append(f"{index}. {error} -> {fix}{suffix}")
        elif lesson:
            rows.append(f"{index}. {lesson}")
    return "\n".join(rows)


def _error_text(view: NodeView) -> str:
    exit_code = "unknown" if view.last_exit_code is None else str(view.last_exit_code)
    trace = prune_trace(view.compiler_error_trace or "")
    return f"exit_code: {exit_code}\n{trace or '(no compiler error trace)'}"


def _render(sections: dict[str, str]) -> str:
    return "\n\n".join(f"=== {name} ===\n{body}" for name, body in sections.items())


def _total_tokens(sections: dict[str, str]) -> int:
    return sum(len(body) // 4 for body in sections.values())


def _trim(sections: dict[str, str], contract_items: list[str], budget_tokens: int, dropped: list[str]) -> None:
    for name in (SECTION_FIXES, SECTION_STATUS):
        if name in sections and _total_tokens(sections) > budget_tokens:
            sections.pop(name)
            dropped.append(name)
    if SECTION_CONTRACTS not in sections or _total_tokens(sections) <= budget_tokens:
        return
    kept = list(contract_items)
    while len(kept) > 1 and _total_tokens(sections) > budget_tokens:
        kept.pop()
        sections[SECTION_CONTRACTS] = "\n\n".join(kept)
    if len(kept) == 1:
        sections[SECTION_CONTRACTS] = kept[0]


def compile_prompt(
    view: NodeView,
    node: str,
    budget_tokens: int = config.PROMPT_BUDGET_TOKENS,
    lessons: Iterable[Any] | None = None,
) -> CompiledPrompt:
    """Compile the fixed-order prompt; deterministic and never raises."""
    try:
        system = _system_rules()
        task = _task_text(view, node)
        sections: dict[str, str] = {SECTION_SYSTEM: system, SECTION_TASK: task}
        dropped: list[str] = []

        contract_items, note = _contract_items(view)
        if note:
            dropped.append(note)
        if contract_items:
            sections[SECTION_CONTRACTS] = "\n\n".join(contract_items)
        status = _status_text()
        if status:
            sections[SECTION_STATUS] = status
        fixes = _fixes_text(lessons)
        if fixes:
            sections[SECTION_FIXES] = fixes
        sections[SECTION_ERROR] = _error_text(view)

        _trim(sections, contract_items, budget_tokens, dropped)
        prefix = hashlib.sha256(f"{system}\n\n{task}".encode("utf-8")).hexdigest()
        return CompiledPrompt(
            text=_render(sections),
            sections=sections,
            tokens_by_section={name: len(body) // 4 for name, body in sections.items()},
            dropped=dropped,
            prefix_hash=prefix,
        )
    except Exception as exc:
        logger.warning("compile_prompt failed: %s", exc)
        fallback = f"node: {node}"
        return CompiledPrompt(
            text=f"=== {SECTION_TASK} ===\n{fallback}",
            sections={SECTION_TASK: fallback},
            tokens_by_section={SECTION_TASK: len(fallback) // 4},
            dropped=["prompt compilation failed"],
            prefix_hash=hashlib.sha256(fallback.encode("utf-8")).hexdigest(),
        )
