"""Offline tests for knowledge.trace.prune_trace."""
from knowledge.trace import TRUNCATION_MARKER, prune_trace

NOISY = """TypeError: Cannot read properties of undefined
    at Object.run (/app/node_modules/lib/index.js:10:5)
    at fn (node:internal/process/task_queues:95:5)
    at handler (/usr/lib/python3.11/site-packages/fastapi/routing.py:22)
    at <frozen importlib._bootstrap>:100
    at processTask (/app/src/pipeline/task.ts:42:11)"""


def test_empty_input_returns_empty_string():
    assert prune_trace("") == ""
    assert prune_trace("   \n  ") == ""


def test_drops_node_internal_frames():
    pruned = prune_trace(NOISY).splitlines()
    assert pruned[0] == "TypeError: Cannot read properties of undefined"
    assert not any("node:internal" in line for line in pruned)
    assert "    at processTask (/app/src/pipeline/task.ts:42:11)" in pruned


def test_drops_site_packages_node_modules_and_frozen():
    kept = prune_trace(NOISY).splitlines()
    assert all("site-packages/" not in line for line in kept)
    assert all("node_modules/" not in line for line in kept)
    assert all("<frozen" not in line for line in kept)
    assert "TypeError: Cannot read properties of undefined" in kept


def test_long_trace_keeps_first_and_last_half():
    raw = "\n".join(f"line-{i}" for i in range(100))
    pruned = prune_trace(raw, max_lines=10).splitlines()
    assert len(pruned) == 11
    assert pruned[0] == "line-0"
    assert pruned[5] == TRUNCATION_MARKER
    assert pruned[-1] == "line-99"
    assert pruned[-5] == "line-95"


def test_short_trace_untouched():
    raw = "ValueError: boom\n  at thing (app/main.py:3:1)"
    assert prune_trace(raw) == raw
