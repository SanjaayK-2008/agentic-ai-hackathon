"""Stack-trace pruning for prompt context."""
import re

TRUNCATION_MARKER = "... [TRUNCATED STACK TRACE] ..."

_NOISE = (
    re.compile(r"^\s*at\s+.*\(node:internal/.*"),
    re.compile(r".*site-packages/"),
    re.compile(r".*node_modules/"),
    re.compile(r".*<frozen .*>"),
)


def prune_trace(raw: str, max_lines: int = 40) -> str:
    """Drop framework noise, then keep head and tail within max_lines."""
    if not raw or not raw.strip():
        return ""
    lines = [line.rstrip() for line in raw.splitlines() if line.strip()]
    kept = [line for line in lines if not any(pattern.search(line) for pattern in _NOISE)]
    if len(kept) > max_lines:
        head = max(1, max_lines // 2)
        tail = max(1, max_lines - head)
        kept = kept[:head] + [TRUNCATION_MARKER] + kept[-tail:]
    return "\n".join(kept)
