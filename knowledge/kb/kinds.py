"""Canonical knowledge-base kinds and the write policy shared by docs and code."""
from __future__ import annotations

KINDS: tuple[str, ...] = (
    "ui",
    "style",
    "prd",
    "status",
    "api",
    "decision",
    "code",
    "lesson",
    "proposal",
)

LESSON_KIND = "lesson"
DEFAULT_KIND = "decision"

# Every actor may write every kind today; the store enforces the actor allow-list.
# Unknown actors or kinds are rejected by can_write(), which callers may opt into.
KB_WRITE_POLICY: dict[str, frozenset[str]] = {
    "tool": frozenset(KINDS),
    "orchestrator": frozenset(KINDS),
    "human": frozenset(KINDS),
}


def is_known_kind(kind: str) -> bool:
    return kind in KINDS


def can_write(actor: str, kind: str) -> bool:
    return kind in KB_WRITE_POLICY.get(actor, frozenset())
