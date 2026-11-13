"""Deterministic architectural context layer.

Pure package: nothing here imports the database, the knowledge base, events,
HTTP clients or LLM libraries. That boundary is enforced by a test.
"""
from knowledge.context.assembler import (
    PROJECT_KNOWLEDGE_MARKER,
    CodebaseContext,
    fetch_architectural_context,
    redact,
    render_project_knowledge,
)
from knowledge.context.extract import (
    extract_file_symbols,
    extract_symbols,
    is_code_file,
    workspace_symbols,
)
from knowledge.context.normalize import NormalizedState, normalize_state
from knowledge.context.tokens import (
    CHARS_PER_TOKEN,
    MAX_CONTEXT_TOKENS,
    SECTION_CAPS,
    count_tokens,
    truncate_to_tokens,
)

__all__ = [
    "CHARS_PER_TOKEN",
    "CodebaseContext",
    "MAX_CONTEXT_TOKENS",
    "NormalizedState",
    "PROJECT_KNOWLEDGE_MARKER",
    "SECTION_CAPS",
    "count_tokens",
    "extract_file_symbols",
    "extract_symbols",
    "fetch_architectural_context",
    "is_code_file",
    "normalize_state",
    "redact",
    "render_project_knowledge",
    "truncate_to_tokens",
    "workspace_symbols",
]
