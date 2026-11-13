"""Tests for the deterministic architectural-context layer."""
import ast
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from knowledge.context import (
    CHARS_PER_TOKEN,
    MAX_CONTEXT_TOKENS,
    PROJECT_KNOWLEDGE_MARKER,
    SECTION_CAPS,
    count_tokens,
    fetch_architectural_context,
    normalize_state,
    truncate_to_tokens,
)
from knowledge.context.assembler import redact

CONTEXT_DIR = Path(__file__).resolve().parent.parent / "knowledge" / "context"
FORBIDDEN_ROOTS = {
    "requests",
    "httpx",
    "urllib",
    "http",
    "aiohttp",
    "openai",
    "anthropic",
    "sentence_transformers",
    "transformers",
    "torch",
    "psycopg",
    "psycopg2",
}
FORBIDDEN_KNOWLEDGE = {
    "knowledge.db",
    "knowledge.kb",
    "knowledge.events",
    "knowledge.retrieve",
    "knowledge.ingest",
    "knowledge.metering",
    "knowledge.router",
    "knowledge.adapter",
    "knowledge.api",
    "knowledge.orchestrator",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_context_package_import_boundary():
    files = sorted(CONTEXT_DIR.glob("*.py"))
    assert files, "context package must exist"
    for path in files:
        for module in _imports(path):
            root = module.split(".")[0]
            assert root not in FORBIDDEN_ROOTS, f"{path.name} imports {module}"
            assert not any(module == banned or module.startswith(banned + ".") for banned in FORBIDDEN_KNOWLEDGE), (
                f"{path.name} imports {module}"
            )


def test_normalizer_accepts_every_spelling():
    camel = normalize_state(
        {
            "sessionId": "s-1",
            "currentTask": {"title": "Fix button", "description": "tokens", "targetFiles": ["ui/a.tsx"]},
            "errorContext": {"stderr": "boom", "retryCount": 2},
            "workspaceDir": "/tmp/ws",
        }
    )
    snake = normalize_state(
        {
            "session_id": "s-1",
            "current_task": {"title": "Fix button", "description": "tokens", "target_files": ["ui/a.tsx"]},
            "stderr": "boom",
            "retry_count": 2,
            "workspace_dir": "/tmp/ws",
        }
    )
    assert camel == snake
    assert (camel.task_title, camel.retry_count, camel.workspace_dir) == ("Fix button", 2, "/tmp/ws")
    assert camel.stderr == "boom"


def test_normalizer_task_string_and_modifications():
    view = normalize_state({"task": "rename widget", "current_modifications": {"src/a.py": "print(1)"}})
    assert view.task_title == "rename widget"
    assert view.target_files == ("src/a.py",)
    assert view.modifications[0]["file_path"] == "src/a.py"


def test_token_counting_and_budgets():
    assert CHARS_PER_TOKEN == 3.8
    assert count_tokens("") == 0
    assert count_tokens("a" * 38) == 10
    assert count_tokens("a" * 39) == 11
    assert sum(SECTION_CAPS.values()) <= MAX_CONTEXT_TOKENS
    capped = truncate_to_tokens("x" * 10000, 100)
    assert count_tokens(capped) <= 100


def test_assembly_is_xml_and_deterministic(tmp_path):
    (tmp_path / "ui").mkdir()
    source = tmp_path / "ui" / "Button.tsx"
    source.write_text(
        'export function PrimaryButton(label: string) { return label; }\n',
        encoding="utf-8",
    )
    state = {
        "currentTask": {"title": "Fix button", "description": "use token", "targetFiles": ["ui/Button.tsx"]},
        "workspaceDir": str(tmp_path),
    }
    first = fetch_architectural_context(state, "Fix button")
    second = fetch_architectural_context(state, "Fix button")
    assert first.text == second.text
    assert first.files == ["ui/Button.tsx"]
    ET.fromstring(first.text)
    assert "PrimaryButton" in first.text
    assert 'path="ui/Button.tsx"' in first.text


def test_project_knowledge_block_follows_xml(tmp_path):
    source = tmp_path / "a.py"
    source.write_text("def run(x):\n    return x\n", encoding="utf-8")
    state = {"currentTask": {"title": "t", "targetFiles": ["a.py"]}, "workspaceDir": str(tmp_path)}
    ctx = fetch_architectural_context(
        state, "t", project_knowledge=[{"kind": "style", "key": "tokens", "content": "use tokens"}]
    )
    xml_part, knowledge = ctx.text.split(PROJECT_KNOWLEDGE_MARKER, 1)
    ET.fromstring(xml_part.strip())
    assert "use tokens" in knowledge


def test_traversal_and_missing_workspace_are_ignored(tmp_path):
    outside = tmp_path.parent / "outside_secret.ts"
    outside.write_text("export const leak = 1;\n", encoding="utf-8")
    try:
        state = {"currentTask": {"title": "t", "targetFiles": ["../outside_secret.ts"]}, "workspaceDir": str(tmp_path)}
        ctx = fetch_architectural_context(state, "t")
        assert ctx.text == "" and ctx.files == []
    finally:
        outside.unlink(missing_ok=True)

    empty = fetch_architectural_context({"currentTask": {"title": "t"}}, "t")
    assert not empty


def test_secrets_are_redacted(tmp_path):
    source = tmp_path / "cfg.py"
    source.write_text('password = "hunter2"\n', encoding="utf-8")
    state = {
        "currentTask": {"title": "t", "targetFiles": ["cfg.py"]},
        "compilerErrorTrace": "401 Bearer abc.def.ghi api_key=sk-123",
        "workspaceDir": str(tmp_path),
    }
    ctx = fetch_architectural_context(state, "t")
    assert "hunter2" not in ctx.text
    assert "abc.def.ghi" not in ctx.text
    assert "sk-123" not in ctx.text
    assert "REDACTED" in ctx.text
    assert redact("-----BEGIN RSA PRIVATE KEY-----\nxx\n-----END RSA PRIVATE KEY-----").startswith("[REDACTED")


def test_escaped_content_keeps_xml_well_formed(tmp_path):
    source = tmp_path / "cmp.tsx"
    source.write_text("export const Box = () => <div>a & b</div>;\n", encoding="utf-8")
    state = {"currentTask": {"title": "a & b", "targetFiles": ["cmp.tsx"]}, "workspaceDir": str(tmp_path)}
    ctx = fetch_architectural_context(state, "a & b")
    root = ET.fromstring(ctx.text)
    assert root.tag == "codebase_context"
    assert "a & b" in root.findtext(".//title")


def test_state_derived_kb_query(monkeypatch):
    from knowledge import kb

    calls = {}

    def fake_read(**kwargs):
        calls.update(kwargs)
        return type("R", (), {"found": False, "items": []})()

    monkeypatch.setattr(kb, "_read", fake_read)
    monkeypatch.setattr(kb, "log_event", lambda *args, **kwargs: None)

    kb.read(state={"currentTask": {"title": "Fix button", "description": "tokens"}})
    assert calls["query"] == "Fix button tokens"

    kb.read(task={"title": "Add refunds"})
    assert calls["query"] == "Add refunds"

    kb.read(query="explicit", state={"currentTask": {"title": "ignored"}})
    assert calls["query"] == "explicit"


def test_guard_prefers_live_workspace(tmp_path, monkeypatch):
    from knowledge.guards import symbols

    source = tmp_path / "button.ts"
    source.write_text("export function Button(label: string) { return label; }\n", encoding="utf-8")

    def db_down():
        raise RuntimeError("db down")

    monkeypatch.setattr(symbols, "_fetch_symbols", db_down)
    monkeypatch.setattr(symbols, "_record_guard", lambda *args, **kwargs: None)

    live = symbols.check_symbols('import { Button } from "./button";\n', "ts", workspace=str(tmp_path))
    assert live.ok is True
    invented = symbols.check_symbols('import { Buton } from "./button";\n', "ts", workspace=str(tmp_path))
    assert invented.ok is False
    assert invented.unknown[0].suggestion == "Button"


def test_adapter_merges_code_context_with_knowledge(tmp_path, monkeypatch):
    from knowledge.adapter import build_node_inputs

    source = tmp_path / "ui" / "Button.tsx"
    source.parent.mkdir()
    source.write_text("export function PrimaryButton() { return null; }\n", encoding="utf-8")

    monkeypatch.setattr(
        "knowledge.adapter.assemble_context",
        lambda *args, **kwargs: type("R", (), {"context": "kb facts", "files": ["prd.md"]})(),
    )
    monkeypatch.setattr("knowledge.adapter.log_event", lambda *args, **kwargs: None)
    monkeypatch.setattr("knowledge.adapter.check_budget", lambda *args, **kwargs: type(
        "B", (), {"spent_usd": 0.0, "limit_usd": 10.0, "remaining_usd": 10.0, "state": "ok"}
    )())

    state = {
        "session_id": "11111111-1111-1111-1111-111111111111",
        "ticket_id": "T-1",
        "current_task": {"title": "Fix button", "description": "tokens", "target_files": ["ui/Button.tsx"]},
        "workspace_dir": str(tmp_path),
    }
    inputs = build_node_inputs(state, "developer")
    assert inputs["context"].startswith("<codebase_context")
    assert PROJECT_KNOWLEDGE_MARKER in inputs["context"]
    assert "kb facts" in inputs["context"]
    assert inputs["files"] == ["prd.md"]
    assert json.dumps(inputs["status_summary"])
