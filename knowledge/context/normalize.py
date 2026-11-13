"""Accept every documented state spelling and produce one normalized view.

Pure module: no database, knowledge-base, event, HTTP or LLM imports.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Mapping

logger = logging.getLogger(__name__)

_CAMEL = re.compile(r"(?<!^)(?=[A-Z])")

_MODIFICATION_KEYS = (
    "current_modifications",
    "current_file_modifications",
    "modifications",
    "file_modifications",
    "files_changed",
)
_TARGET_KEYS = ("target_files", "files", "paths")
_TASK_KEYS = ("current_task", "task", "active_task")
_TITLE_KEYS = ("title", "name", "summary")
_DESCRIPTION_KEYS = ("description", "details", "body")
_ERROR_CONTAINER_KEYS = ("error_context", "error", "errors")
_TRACE_KEYS = ("compiler_error_trace", "stderr", "trace", "error_trace", "compiler_errors")
_RETRY_KEYS = ("retry_count", "retries", "attempts", "retry")
_WORKSPACE_KEYS = ("workspace_dir", "workspace", "root", "repo_root", "cwd")


def _snake(key: str) -> str:
    if not isinstance(key, str):
        return str(key)
    if "_" in key or key.islower():
        return key
    return _CAMEL.sub("_", key).lower()


def _normalized_dict(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {}
    return {_snake(str(key)): val for key, val in value.items()}


def _first(mapping: Mapping[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return None


def _as_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return max(0, int(value.strip()))
    return 0


def _as_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_files(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,) if value.strip() else ()
    if isinstance(value, (list, tuple, set)):
        return tuple(str(item) for item in value if isinstance(item, (str, bytes)) and str(item).strip())
    return ()


def _as_modifications(value: Any) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    if isinstance(value, Mapping):
        for path, content in value.items():
            rows.append({"file_path": str(path), "content": content})
    elif isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, Mapping):
                mapped = _normalized_dict(item)
                path = _first(mapped, ("file_path", "path", "file"))
                if path:
                    rows.append({"file_path": str(path), **mapped})
            elif isinstance(item, str) and item.strip():
                rows.append({"file_path": item.strip()})
    return tuple(sorted(rows, key=lambda row: str(row.get("file_path", ""))))


def _task_fields(raw: Any) -> tuple[str, str, tuple[str, ...]]:
    if isinstance(raw, str):
        return raw.strip(), "", ()
    task = _normalized_dict(raw)
    title = _as_str(_first(task, _TITLE_KEYS))
    description = _as_str(_first(task, _DESCRIPTION_KEYS))
    files = _as_files(_first(task, _TARGET_KEYS))
    return title, description, files


@dataclass(frozen=True)
class NormalizedState:
    """Prompt-facing state with every alias resolved."""

    session_id: str = ""
    ticket_id: str = ""
    original_prompt: str = ""
    task_title: str = ""
    task_description: str = ""
    target_files: tuple[str, ...] = field(default_factory=tuple)
    modifications: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    stderr: str = ""
    retry_count: int = 0
    graph_status: str = "ROUTING"
    workspace_dir: str = ""

    def task_text(self) -> str:
        parts = [part for part in (self.task_title, self.task_description) if part]
        return ". ".join(parts).strip()

    def files(self) -> list[str]:
        seen: list[str] = []
        for path in self.target_files:
            if path not in seen:
                seen.append(path)
        return seen


def normalize_state(state: Any) -> NormalizedState:
    """Resolve snake/camel and nested/flat spellings; never raises."""
    try:
        data = _normalized_dict(state)
        task_raw = _first(data, _TASK_KEYS)
        title, description, files = _task_fields(task_raw)
        if isinstance(task_raw, (str, type(None))) or not task_raw:
            title = title or _as_str(data.get("task_title")) or _as_str(data.get("title"))

        container = _first(data, _ERROR_CONTAINER_KEYS)
        container_map = _normalized_dict(container)
        stderr = _as_str(_first(container_map, _TRACE_KEYS))
        if not stderr and isinstance(container, str):
            stderr = container.strip()
        if not stderr:
            stderr = _as_str(_first(data, _TRACE_KEYS))

        retry = _first(data, _RETRY_KEYS)
        if retry is None:
            retry = _first(container_map, _RETRY_KEYS)

        modifications = _as_modifications(_first(data, _MODIFICATION_KEYS))
        if not files and modifications:
            files = tuple(row["file_path"] for row in modifications)

        prompt = _as_str(_first(data, ("original_prompt", "prompt", "task_text")))
        return NormalizedState(
            session_id=_as_str(data.get("session_id")),
            ticket_id=_as_str(data.get("ticket_id")),
            original_prompt=prompt,
            task_title=title,
            task_description=description,
            target_files=files,
            modifications=modifications,
            stderr=stderr,
            retry_count=_as_int(retry),
            graph_status=_as_str(data.get("graph_status")) or "ROUTING",
            workspace_dir=_as_str(_first(data, _WORKSPACE_KEYS)),
        )
    except Exception as exc:
        logger.warning("normalize_state failed (%s); returning empty view", exc)
        return NormalizedState()
