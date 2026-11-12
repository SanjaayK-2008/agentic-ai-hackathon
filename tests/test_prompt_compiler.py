"""Offline tests for knowledge.prompt_compiler."""
import pytest

from knowledge import kb
from knowledge.prompt_compiler import (
    SECTION_CONTRACTS,
    SECTION_ERROR,
    SECTION_FIXES,
    SECTION_STATUS,
    SECTION_SYSTEM,
    SECTION_TASK,
    compile_prompt,
)
from knowledge.state import NodeView

CONTRACTS = [
    {"kind": "ui", "key": "Card.tsx", "content": "export function Card(props: Props) { return <div />; }" + "x" * 120},
    {"kind": "ui", "key": "Modal.tsx", "content": "export function Modal(props: Props) { return <dialog />; }" + "y" * 120},
    {"kind": "api", "key": "openapi.yaml", "content": "paths:\n  /refund:\n    post: createRefund" + "z" * 120},
]
LESSONS = [
    {"error": "TypeError: Cannot read properties of undefined", "fix": "guard optional value", "times_seen": 2},
    {"error": "TS2307: Cannot find module", "fix": "use a contract symbol", "times_seen": 1},
]
TRACE = "TypeError: Cannot read properties of undefined 'total'\n    at run (/app/src/a.ts:10:5)"


class Item:
    def __init__(self, kind, key, content, version=1):
        self.kind = kind
        self.key = key
        self.content = content
        self.version = version

    def text(self):
        return self.content


class Result:
    def __init__(self, items):
        self.items = items
        self.found = bool(items)


@pytest.fixture
def fake_kb(monkeypatch):
    def fake_read(key=None, query=None, kinds=None, conn=None):
        if key is not None:
            if key == "project" and (kinds is None or "status" in kinds):
                return Result([Item("status", "project", "Phase 2 in progress")])
            return Result([])
        return Result([Item(row["kind"], row["key"], row["content"]) for row in CONTRACTS])

    monkeypatch.setattr(kb, "read", fake_read)
    return fake_read


def make_view(**overrides):
    base = {
        "session_id": "sess-1",
        "ticket_id": "T-1",
        "task_title": "Add refund button",
        "task_description": "Render a PrimaryButton inside Modal",
        "target_files": ["ui/Modal.tsx"],
        "retry_count": 1,
        "compiler_error_trace": TRACE,
        "last_exit_code": 2,
        "graph_status": "CODING",
    }
    base.update(overrides)
    return NodeView(**base)


def test_deterministic_output(fake_kb):
    view = make_view()
    first = compile_prompt(view, "developer", lessons=LESSONS)
    second = compile_prompt(view, "developer", lessons=LESSONS)
    assert first.text == second.text
    assert first.prefix_hash == second.prefix_hash
    assert first.tokens_by_section == second.tokens_by_section


def test_section_order_and_contents(fake_kb):
    compiled = compile_prompt(make_view(), "developer", budget_tokens=10**6, lessons=LESSONS)
    assert list(compiled.sections) == [
        SECTION_SYSTEM,
        SECTION_TASK,
        SECTION_CONTRACTS,
        SECTION_STATUS,
        SECTION_FIXES,
        SECTION_ERROR,
    ]
    assert "// ui/Card.tsx" in compiled.sections[SECTION_CONTRACTS]
    assert "Phase 2 in progress" in compiled.sections[SECTION_STATUS]
    assert "guard optional value" in compiled.sections[SECTION_FIXES]
    assert "exit_code: 2" in compiled.sections[SECTION_ERROR]
    assert compiled.dropped == []


def test_mandatory_sections_survive_tiny_budget(fake_kb):
    compiled = compile_prompt(make_view(), "developer", budget_tokens=1, lessons=LESSONS)
    assert SECTION_SYSTEM in compiled.sections
    assert SECTION_TASK in compiled.sections
    assert SECTION_ERROR in compiled.sections


def test_trim_order_fixes_then_status(fake_kb):
    view = make_view()
    full = compile_prompt(view, "developer", budget_tokens=10**6, lessons=LESSONS)
    budget = (
        sum(full.tokens_by_section.values())
        - full.tokens_by_section[SECTION_FIXES]
        - full.tokens_by_section[SECTION_STATUS]
    )
    trimmed = compile_prompt(view, "developer", budget_tokens=budget, lessons=LESSONS)
    assert trimmed.dropped[:2] == [SECTION_FIXES, SECTION_STATUS]
    assert SECTION_FIXES not in trimmed.sections
    assert SECTION_STATUS not in trimmed.sections
    assert SECTION_CONTRACTS in trimmed.sections
    assert SECTION_SYSTEM in trimmed.sections and SECTION_ERROR in trimmed.sections


def test_contracts_trimmed_to_one_item(fake_kb):
    compiled = compile_prompt(make_view(), "developer", budget_tokens=1, lessons=LESSONS)
    assert compiled.sections[SECTION_CONTRACTS].count("// ") == 1


def test_budget_keeps_everything_when_generous(fake_kb):
    compiled = compile_prompt(make_view(), "developer", budget_tokens=10**6, lessons=LESSONS)
    assert sum(compiled.tokens_by_section.values()) <= 10**6
    assert SECTION_CONTRACTS in compiled.sections


def test_prefix_hash_stable_when_only_trace_changes(fake_kb):
    first = compile_prompt(make_view(), "developer", lessons=LESSONS)
    second = compile_prompt(
        make_view(compiler_error_trace="ValueError: different failure\n  at x (/app/b.ts:1:1)"),
        "developer",
        lessons=LESSONS,
    )
    assert first.prefix_hash == second.prefix_hash
    assert first.sections[SECTION_ERROR] != second.sections[SECTION_ERROR]


def test_kb_degradation_gives_empty_contracts_and_note(fake_kb, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(kb, "read", boom)
    compiled = compile_prompt(make_view(), "developer", budget_tokens=10**6, lessons=LESSONS)
    assert SECTION_CONTRACTS not in compiled.sections
    assert any("kb unavailable" in note for note in compiled.dropped)
    assert SECTION_SYSTEM in compiled.sections
    assert SECTION_ERROR in compiled.sections


def test_missing_task_still_compiles(fake_kb):
    compiled = compile_prompt(make_view(task_title=None, task_description=None), "developer", lessons=[])
    assert compiled.text
    assert SECTION_TASK in compiled.sections
    assert SECTION_SYSTEM in compiled.sections
