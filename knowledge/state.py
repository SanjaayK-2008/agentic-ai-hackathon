"""Typed SDLC state shared by adapter, prompt compiler and router."""
from __future__ import annotations

import logging
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


class Operation(str, Enum):
    CREATE = "CREATE"
    MODIFY = "MODIFY"
    DELETE = "DELETE"


class GraphStatus(str, Enum):
    ROUTING = "ROUTING"
    CODING = "CODING"
    TESTING = "TESTING"
    BLOCKED = "BLOCKED"
    DONE = "DONE"


class Task(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    title: str
    description: str = ""
    target_files: list[str] = Field(default_factory=list)
    dependencies: list[UUID] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.PENDING


class CodeDelta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    file_path: str
    operation: Operation
    content: str = ""
    previous_hash: str | None = None
    new_hash: str | None = None


class SDLCState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ticket_id: str
    session_id: UUID
    original_prompt: str
    architecture_spec: str | None = None
    task_queue: list[Task] = Field(default_factory=list)
    current_task: Task | None = None
    workspace_dir: str
    sandbox_container_id: str | None = None
    current_file_modifications: list[CodeDelta] = Field(default_factory=list)
    compiler_error_trace: str | None = None
    last_exit_code: int | None = None
    retry_count: int = Field(default=0, ge=0, le=3)
    graph_status: GraphStatus = GraphStatus.ROUTING


class NodeView(BaseModel):
    """Prompt-facing subset; every field has a usable default."""

    session_id: str = ""
    ticket_id: str = ""
    task_title: str | None = None
    task_description: str | None = None
    target_files: list[str] = Field(default_factory=list)
    retry_count: int = 0
    compiler_error_trace: str | None = None
    last_exit_code: int | None = None
    graph_status: str = "ROUTING"


class StateCheck(BaseModel):
    ok: bool
    errors: list[str] = Field(default_factory=list)
    state: SDLCState | None = None
    view: NodeView | None = None


CAMEL_TO_SNAKE = {
    "ticketId": "ticket_id",
    "sessionId": "session_id",
    "originalPrompt": "original_prompt",
    "architectureSpec": "architecture_spec",
    "taskQueue": "task_queue",
    "currentTask": "current_task",
    "workspaceDir": "workspace_dir",
    "sandboxContainerId": "sandbox_container_id",
    "currentFileModifications": "current_file_modifications",
    "compilerErrorTrace": "compiler_error_trace",
    "lastExitCode": "last_exit_code",
    "retryCount": "retry_count",
    "graphStatus": "graph_status",
    "filePath": "file_path",
    "previousHash": "previous_hash",
    "newHash": "new_hash",
    "targetFiles": "target_files",
}


def normalize_keys(data: Any) -> Any:
    """Recursively map blueprint camelCase keys to snake_case."""
    if isinstance(data, dict):
        return {CAMEL_TO_SNAKE.get(key, key): normalize_keys(value) for key, value in data.items()}
    if isinstance(data, list):
        return [normalize_keys(item) for item in data]
    return data


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _as_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def build_view(data: dict[str, Any]) -> NodeView:
    """Best-effort view from whatever fields are usable."""
    task = data.get("current_task")
    task = task if isinstance(task, dict) else {}
    files = task.get("target_files")
    retry_count = _as_int(data.get("retry_count"))
    return NodeView(
        session_id=str(data.get("session_id") or ""),
        ticket_id=str(data.get("ticket_id") or ""),
        task_title=_as_str(task.get("title")),
        task_description=_as_str(task.get("description")),
        target_files=[f for f in files if isinstance(f, str)] if isinstance(files, list) else [],
        retry_count=retry_count if retry_count is not None else 0,
        compiler_error_trace=_as_str(data.get("compiler_error_trace")),
        last_exit_code=_as_int(data.get("last_exit_code")),
        graph_status=str(data.get("graph_status") or "ROUTING"),
    )


def view_from_state(state: SDLCState) -> NodeView:
    """Build the prompt view from validated state."""
    task = state.current_task
    return NodeView(
        session_id=str(state.session_id),
        ticket_id=state.ticket_id,
        task_title=task.title if task else None,
        task_description=task.description if task else None,
        target_files=list(task.target_files) if task else [],
        retry_count=state.retry_count,
        compiler_error_trace=state.compiler_error_trace,
        last_exit_code=state.last_exit_code,
        graph_status=state.graph_status.value,
    )


def validate_state(data: Any, strict: bool = False) -> StateCheck:
    """Validate state at a boundary; never raises."""
    try:
        if not isinstance(data, dict):
            return StateCheck(ok=False, errors=["state must be an object"])
        normalized = normalize_keys(data)
        try:
            state = SDLCState.model_validate(normalized)
        except ValidationError as exc:
            errors = [
                f"{'.'.join(str(part) for part in err['loc']) or 'state'}: {err['msg']}"
                for err in exc.errors()
            ] or ["invalid state"]
            if strict:
                return StateCheck(ok=False, errors=errors, state=None, view=None)
            return StateCheck(ok=False, errors=errors, state=None, view=build_view(normalized))
        return StateCheck(ok=True, errors=[], state=state, view=view_from_state(state))
    except Exception as exc:
        logger.warning("validate_state failed: %s", exc)
        return StateCheck(ok=False, errors=["state could not be validated"])
