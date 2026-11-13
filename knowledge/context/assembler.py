"""Deterministic code-context assembly from the live workspace.

Pure module: no database, knowledge-base, event, HTTP or LLM imports.

The output is one ``<codebase_context>`` XML document. Project knowledge, when
supplied by the caller, is appended as a separate ``--- PROJECT KNOWLEDGE ---``
block after the XML.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable as IterableABC
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping
from xml.sax.saxutils import escape, quoteattr

from knowledge.context.extract import extract_symbols
from knowledge.context.normalize import NormalizedState, normalize_state
from knowledge.context.tokens import (
    MAX_CONTEXT_TOKENS,
    SECTION_CAPS,
    count_tokens,
    truncate_to_tokens,
)
from knowledge.trace import prune_trace

logger = logging.getLogger(__name__)

PROJECT_KNOWLEDGE_MARKER = "--- PROJECT KNOWLEDGE ---"
MAX_FILE_BYTES = 50000

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_SECRET_ASSIGN = re.compile(
    r"(?i)\b(api[_-]?key|password|passwd|secret)\b(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;}\]]+)"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")


def redact(text: str) -> str:
    """Strip private keys, credential assignments and bearer tokens."""
    text = _PRIVATE_KEY.sub("[REDACTED_PRIVATE_KEY]", text)
    text = _SECRET_ASSIGN.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", text)
    return _BEARER.sub("Bearer [REDACTED]", text)


@dataclass(frozen=True)
class CodebaseContext:
    text: str = ""
    files: list[str] = field(default_factory=list)
    tokens: int = 0
    tokens_by_section: dict[str, int] = field(default_factory=dict)
    truncated: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.text)


@dataclass
class _FileBlock:
    path: str
    path_attr: str
    content: str
    source: str
    operation: str | None = None


def _read_file(root: Path, raw_path: str) -> str | None:
    """Read a file only when it resolves inside the workspace and fits the size cap."""
    if not raw_path:
        return None
    try:
        candidate = Path(raw_path)
        resolved = (root / candidate if not candidate.is_absolute() else candidate).resolve()
        resolved.relative_to(root)
        if not resolved.is_file() or resolved.stat().st_size > MAX_FILE_BYTES:
            return None
        return resolved.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None


def _collect_files(view: NormalizedState, root: Path) -> list[_FileBlock]:
    operations: dict[str, str] = {}
    contents: dict[str, str] = {}
    for row in view.modifications:
        path = str(row.get("file_path") or "")
        if not path:
            continue
        operation = str(row.get("operation") or "").upper()
        if operation in {"CREATE", "MODIFY", "DELETE"}:
            operations[path] = operation
        content = row.get("content")
        if isinstance(content, str):
            contents[path] = content

    paths = list(dict.fromkeys(list(view.target_files) + list(contents) + list(operations)))
    blocks: list[_FileBlock] = []
    for path in paths:
        if operations.get(path) == "DELETE":
            continue
        disk = _read_file(root, path)
        source = "disk"
        content = disk
        if content is None:
            content = contents.get(path)
            source = "state"
        if content is None:
            continue
        blocks.append(
            _FileBlock(
                path=path,
                path_attr=quoteattr(path),
                content=redact(content),
                source=source,
                operation=operations.get(path),
            )
        )
    return sorted(blocks, key=lambda block: block.path)


def _render_files(blocks: list[_FileBlock]) -> tuple[str, list[str], list[str]]:
    """Return the files section, included paths, and truncation notes."""
    if not blocks:
        return "", [], []
    lines: list[str] = []
    included: list[str] = []
    truncated: list[str] = []
    cap = SECTION_CAPS["files"]
    used = 0
    for block in blocks:
        attrs = f" path={block.path_attr} source={quoteattr(block.source)}"
        if block.operation:
            attrs += f" operation={quoteattr(block.operation)}"
        rendered = f"<file{attrs}>{escape(block.content)}</file>"
        cost = count_tokens(rendered)
        if used + cost > cap:
            if not lines:
                room = max(1, cap - used)
                kept = truncate_to_tokens(block.content, room - 20)
                if not kept:
                    break
                lines.append(f"<file{attrs}>{escape(kept)}</file>")
                included.append(block.path)
            truncated.append(f"files:{block.path}")
            break
        lines.append(rendered)
        included.append(block.path)
        used += cost
    return "\n".join(lines), included, truncated


def _render_symbols(blocks: list[_FileBlock]) -> tuple[str, list[str]]:
    rows: list[str] = []
    for block in blocks:
        for symbol in extract_symbols(block.path, block.content):
            attrs = (
                f" file={quoteattr(block.path)} name={quoteattr(str(symbol['name']))}"
                f" kind={quoteattr(str(symbol.get('kind', '')))}"
            )
            if symbol.get("arity") is not None:
                attrs += f" arity={quoteattr(str(symbol['arity']))}"
            rows.append(f"<symbol{attrs}/>")
    rows = sorted(dict.fromkeys(rows))
    truncated: list[str] = []
    cap = SECTION_CAPS["symbols"]
    kept: list[str] = []
    used = 0
    for row in rows:
        cost = count_tokens(row)
        if used + cost > cap:
            truncated.append("symbols")
            break
        kept.append(row)
        used += cost
    return "\n".join(kept), truncated


def _render_errors(view: NormalizedState) -> tuple[str, list[str]]:
    trace = redact(prune_trace(view.stderr or ""))
    if not trace:
        return "", []
    cap = SECTION_CAPS["errors"]
    body = escape(trace)
    if count_tokens(body) > cap:
        body = escape(truncate_to_tokens(trace, cap))
        return body, ["errors"]
    return body, []


def render_project_knowledge(items: Any) -> str:
    """Render caller-supplied KB rows; accepts a string, mappings or objects."""
    if items is None:
        return ""
    if isinstance(items, str):
        return redact(items.strip())
    if isinstance(items, Mapping):
        items = [items]
    if not isinstance(items, IterableABC):
        return ""
    rows: list[str] = []
    for item in items:
        if isinstance(item, Mapping):
            kind = str(item.get("kind", ""))
            key = str(item.get("key", ""))
            content = item.get("content")
            version = item.get("version")
        else:
            kind = str(getattr(item, "kind", ""))
            key = str(getattr(item, "key", ""))
            content = getattr(item, "content", None)
            version = getattr(item, "version", None)
        if hasattr(content, "text") and callable(content.text):
            content = content.text()
        body = content if isinstance(content, str) else ""
        if not body:
            continue
        header = f"// {kind}/{key}" + (f" (v{version})" if version else "")
        rows.append(f"{header}\n{redact(body)}")
    return truncate_to_tokens("\n\n".join(rows), SECTION_CAPS["project_knowledge"])


def _task_section(view: NormalizedState, task: str) -> str:
    title = task.strip() or view.task_title
    lines = ["<task>"]
    if title:
        lines.append(f"<title>{escape(title)}</title>")
    if view.task_description:
        lines.append(f"<description>{escape(view.task_description)}</description>")
    if view.target_files:
        lines.append(f"<target_files>{escape(', '.join(view.target_files))}</target_files>")
    lines.append(f"<retry_count>{view.retry_count}</retry_count>")
    lines.append("</task>")
    return "\n".join(lines)


def fetch_architectural_context(
    state: Any,
    task: str | None = None,
    *,
    project_knowledge: Any = None,
    workspace: str | Path | None = None,
    max_tokens: int = MAX_CONTEXT_TOKENS,
) -> CodebaseContext:
    """Assemble code context from disk; deterministic and never raises.

    Returns an empty result when there is nothing concrete to assemble, so callers
    can fall back to their legacy knowledge block without changing behaviour.
    """
    try:
        view = normalize_state(state)
        root_value = workspace or view.workspace_dir or "."
        root = Path(root_value).resolve()
        blocks = _collect_files(view, root)
        if not blocks:
            return CodebaseContext()

        files_body, included, file_truncations = _render_files(blocks)
        symbols_body, symbol_truncations = _render_symbols(blocks)
        errors_body, error_truncations = _render_errors(view)

        sections = {
            "task": _task_section(view, task or view.task_text()),
            "files": files_body,
            "symbols": symbols_body,
            "errors": errors_body,
        }
        body = [
            '<codebase_context version="1">',
            sections["task"],
            f"<files>\n{sections['files']}\n</files>" if sections["files"] else "<files/>",
            f"<symbols>\n{sections['symbols']}\n</symbols>" if sections["symbols"] else "<symbols/>",
            f"<errors>{sections['errors']}</errors>" if sections["errors"] else "<errors/>",
            "</codebase_context>",
        ]
        text = "\n".join(body)

        knowledge = render_project_knowledge(project_knowledge)
        if knowledge:
            text = f"{text}\n\n{PROJECT_KNOWLEDGE_MARKER}\n{knowledge}"
        if count_tokens(text) > max_tokens:
            text = truncate_to_tokens(text, max_tokens)

        return CodebaseContext(
            text=text,
            files=included,
            tokens=count_tokens(text),
            tokens_by_section={name: count_tokens(body_text) for name, body_text in sections.items()},
            truncated=file_truncations + symbol_truncations + error_truncations,
        )
    except Exception as exc:
        logger.warning("architectural context assembly failed (%s); returning empty context", exc)
        return CodebaseContext()
