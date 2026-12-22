import importlib
import os
import sys
from types import SimpleNamespace

import pytest

from knowledge import config
from knowledge.context import tokens
from knowledge.context.types import AssembledContext, FileEntry, LayerResult, MapEntry


def _restore_environment(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def test_section_and_prompt_budget_defaults():
    assert config.MAX_CONTEXT_TOKENS == 28000
    assert config.CHARS_PER_TOKEN == 3.8
    assert config.TOKEN_SAFETY == 1.10
    assert config.PROMPT_BUDGET_TOKENS == config.MAX_CONTEXT_TOKENS + 8000
    assert sum(tokens.SECTION_CAPS.values()) <= config.MAX_CONTEXT_TOKENS
    assert config.CONTEXT_TOKEN_CAP == 1200
    assert config.CONTEXT_MAX_SCAN_FILES == 5000
    assert config.CONTEXT_MAX_SCAN_BYTES == 200000
    assert config.PINNED_FILE_CAP_BYTES == 24000
    assert config.TARGET_FILE_CAP_BYTES == 80000
    assert config.IMPORT_FILE_CAP_BYTES == 40000
    assert (config.L3_MAX_FILES, config.L4_MAX_FILES) == (24, 8)
    assert config.L4_FILE_CAP_BYTES == 60000
    assert config.STDERR_MAX_LINES == 40
    assert config.REPO_MAP_MAX_SYMBOLS_PER_FILE == 40
    assert config.PAGERANK_DAMPING == 0.85
    assert config.PAGERANK_ITERS == 50
    assert config.PAGERANK_TOL == 1e-9
    assert config.CONTEXT_CACHE_DIR == ".context_cache"
    assert config.CONTEXT_DISK_CACHE is False
    assert config.SANDBOX_ROOT_PREFIXES == ("/workspace", "/app", "/usr/src/app")
    assert config.PINNED_FILES[-1] == ".env.example"
    assert ".env*" in config.HARD_IGNORE_FILES


def test_prompt_budget_invariant_with_kb_cap():
    if not hasattr(config, "KB_READ_TOKEN_CAP"):
        pytest.skip("MISSING: CONTEXT_SPEC does not define KB_READ_TOKEN_CAP")
    assert config.PROMPT_BUDGET_TOKENS >= (
        config.MAX_CONTEXT_TOKENS
        + config.KB_READ_TOKEN_CAP
        + 1200
        + 1500
        + 1500
    )


def test_count_tokens_empty_none_and_monotonic():
    assert tokens.count_tokens("") == 0
    assert tokens.count_tokens(None) == 0
    assert tokens.count_tokens(object()) == 0
    lengths = [10, 20, 40, 80, 160]
    counts = [tokens.count_tokens("a" * length) for length in lengths]
    assert all(left < right for left, right in zip(counts, counts[1:]))
    assert tokens.count_tokens("a" * 38) == 11
    assert tokens.count_tokens("a" * 39) == 12


def test_tiktoken_is_opt_in_and_falls_back(monkeypatch):
    encoding = SimpleNamespace(encode=lambda text: list(text))
    fake = SimpleNamespace(get_encoding=lambda name: encoding)
    monkeypatch.setitem(sys.modules, "tiktoken", fake)
    assert tokens.count_tokens("abcd") == 2

    monkeypatch.setenv("CONTEXT_USE_TIKTOKEN", "1")
    assert tokens.count_tokens("abcd") == 4

    def broken_encoding(name):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(fake, "get_encoding", broken_encoding)
    assert tokens.count_tokens("abcd") == 2


def test_truncate_middle_keeps_ends_marker_and_budget():
    text = "0123456789\n" * 200
    result, truncated = tokens.truncate_middle(text, 120)
    assert truncated is True
    assert tokens.count_tokens(result) <= 120
    assert "\n... [TRUNCATED] ...\n" in result
    assert result.startswith(text[:10])
    assert result.endswith(text[-10:])

    unchanged, truncated = tokens.truncate_middle("short", 120)
    assert (unchanged, truncated) == ("short", False)
    assert tokens.truncate_middle(text, 0) == ("", True)


def test_max_context_env_override_changes_derived_prompt_budget():
    old_max = os.environ.get("MAX_CONTEXT_TOKENS")
    old_prompt = os.environ.get("PROMPT_BUDGET_TOKENS")
    try:
        os.environ["MAX_CONTEXT_TOKENS"] = "1000"
        os.environ.pop("PROMPT_BUDGET_TOKENS", None)
        importlib.reload(config)
        assert config.MAX_CONTEXT_TOKENS == 1000
        assert config.PROMPT_BUDGET_TOKENS == 9000
    finally:
        _restore_environment("MAX_CONTEXT_TOKENS", old_max)
        _restore_environment("PROMPT_BUDGET_TOKENS", old_prompt)
        importlib.reload(config)
        importlib.reload(tokens)


def test_shared_dataclasses_and_independent_defaults():
    entry = FileEntry("a.py", "print(1)\n", error_lines=(1,))
    mapped = MapEntry("a.py", ["def run()"], 0.5)
    first = LayerResult("L5", entries=[entry], map_entries=[mapped])
    second = LayerResult("L2")
    first.diagnostics.append("one")
    assert second.entries == []
    assert second.diagnostics == []
    assert first.entries[0].mode == "full"
    assert first.map_entries[0].score == 0.5

    assembled = AssembledContext(
        text="",
        token_count=0,
        layers={"L5": first},
        dropped=[],
        diagnostics=[],
        sha256="",
        over_budget=False,
        degraded=False,
        elapsed_ms=0.0,
        backend="builtin",
    )
    assert assembled.layers["L5"].entries == [entry]
