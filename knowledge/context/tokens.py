"""Single source of truth for context token counting and budgets.

Invariants:
- ``count_tokens`` is the only estimator used by the code-context layer.
- Every rendered section stays within ``SECTION_CAPS``.
- The rendered total never exceeds ``MAX_CONTEXT_TOKENS`` (28000).
"""
from __future__ import annotations

import math
import os

from knowledge.config import CHARS_PER_TOKEN, MAX_CONTEXT_TOKENS, TOKEN_SAFETY

SECTION_CAPS: dict[str, int] = {
    "files": 6000,
    "modifications": 1800,
    "symbols": 1500,
    "errors": 1500,
    "project_knowledge": 1800,
}


def count_tokens(text: str) -> int:
    if not text:
        return 0
    if os.getenv("CONTEXT_USE_TIKTOKEN") == "1":
        try:
            import tiktoken

            return len(tiktoken.get_encoding("cl100k_base").encode(text))
        except Exception:
            pass
    try:
        return int(math.ceil(len(text) / CHARS_PER_TOKEN * TOKEN_SAFETY))
    except Exception:
        return 0


def char_budget(tokens: int) -> int:
    return max(0, int(tokens * CHARS_PER_TOKEN / TOKEN_SAFETY))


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


def truncate_middle(
    text: str, max_tokens: int, marker: str = "... [TRUNCATED] ..."
) -> tuple[str, bool]:
    if not text:
        return "", False
    if count_tokens(text) <= max_tokens:
        return text, False
    if max_tokens <= 0:
        return "", True
    if count_tokens(marker) > max_tokens:
        return truncate_to_tokens(marker, max_tokens), True

    best = marker
    low, high = 1, len(text)
    while low <= high:
        size = (low + high) // 2
        head_size = (size + 1) // 2
        tail_size = size // 2
        tail = text[-tail_size:] if tail_size else ""
        candidate = f"{text[:head_size]}\n{marker}\n{tail}"
        if count_tokens(candidate) <= max_tokens:
            best = candidate
            low = size + 1
        else:
            high = size - 1
    return best, True


def within_total_budget(text: str) -> bool:
    return count_tokens(text) <= MAX_CONTEXT_TOKENS
