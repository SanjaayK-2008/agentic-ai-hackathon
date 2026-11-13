"""Single source of truth for context token counting and budgets.

Invariants:
- ``count_tokens`` is the only estimator used by the code-context layer.
- Every rendered section stays within ``SECTION_CAPS``.
- The rendered total never exceeds ``MAX_CONTEXT_TOKENS`` (28000).
"""
from __future__ import annotations

import math

CHARS_PER_TOKEN = 3.8
MAX_CONTEXT_TOKENS = 28000

SECTION_CAPS: dict[str, int] = {
    "files": 6000,
    "modifications": 1800,
    "symbols": 1500,
    "errors": 1500,
    "project_knowledge": 1800,
}


def count_tokens(text: str) -> int:
    """Ceiling of chars / 3.8; deterministic and monotonic."""
    if not text:
        return 0
    return int(math.ceil(len(text) / CHARS_PER_TOKEN))


def char_budget(tokens: int) -> int:
    return max(0, int(tokens * CHARS_PER_TOKEN))


def truncate_to_tokens(text: str, max_tokens: int, marker: str = "\n... [truncated]") -> str:
    """Cut at a line boundary when possible so the output stays readable."""
    if max_tokens <= 0:
        return ""
    if count_tokens(text) <= max_tokens:
        return text
    limit = char_budget(max_tokens)
    if limit >= len(marker):
        limit -= len(marker)
    cut = text[: max(0, limit)]
    newline = cut.rfind("\n")
    if newline > len(cut) // 2:
        cut = cut[:newline]
    return cut.rstrip() + marker


def within_total_budget(text: str) -> bool:
    return count_tokens(text) <= MAX_CONTEXT_TOKENS
