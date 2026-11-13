"""Symbol index and hallucinated-reference guard."""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, Field

from knowledge.context.extract import args_at as _args_at
from knowledge.context.extract import extract_file_symbols, iter_code_files, workspace_symbols
from knowledge.events import log_event

logger = logging.getLogger(__name__)

_IMPORT_FROM = re.compile(r"""from\s+['"]([^'"]+)['"]""")
_NAMED_IMPORT = re.compile(r"\{([^}]*)\}")
_NS_IMPORT = re.compile(r"\*\s+as\s+([A-Za-z_$][\w$]*)")
_DEFAULT_IMPORT = re.compile(r"^\s*import\s+(?:type\s+)?([A-Za-z_$][\w$]*)\s*(?:,|from)")
_PY_REL_IMPORT = re.compile(r"^\s*from\s+(\.+[\w.]*)\s+import\s+\(?([^)\n#]+)")
_PY_REL_DOT_IMPORT = re.compile(r"^\s*from\s+(\.+)\s+import\s+\(?([^)\n#]+)")
_CALL = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")


class UnknownSymbol(BaseModel):
    symbol: str
    line: int
    suggestion: str | None = None


class ArityMismatch(BaseModel):
    symbol: str
    line: int
    expected: int
    got: int


class GuardReport(BaseModel):
    ok: bool = True
    unknown: list[UnknownSymbol] = Field(default_factory=list)
    arity_mismatches: list[ArityMismatch] = Field(default_factory=list)
    checked: int = 0
    detail: str = "ok"


def _connect():
    from knowledge.db import get_conn

    return get_conn()


def _norm(path: str | Path) -> str:
    return os.path.normpath(str(path))


def _collect_files(paths: Iterable[str | Path]) -> tuple[list[Path], list[Path]]:
    return iter_code_files(paths)


def _under(source_path: str, root: Path) -> bool:
    normalized = _norm(source_path)
    root_norm = _norm(root)
    return normalized == root_norm or normalized.startswith(root_norm + os.sep)


def index_symbols(paths: Iterable[str | Path]) -> int:
    """Upsert project symbols and drop symbols of deleted files; never raises."""
    try:
        files, roots = _collect_files(paths)
        parsed: dict[str, list[dict[str, Any]]] = {}
        for path in files:
            try:
                parsed[_norm(path)] = extract_file_symbols(path)
            except Exception as exc:
                logger.warning("index_symbols skipped %s: %s", path, exc)

        written = 0
        with _connect() as conn:
            with conn.cursor() as cur:
                for source_path, symbols in parsed.items():
                    cur.execute("DELETE FROM kb_symbols WHERE source_path = %s", (source_path,))
                    for symbol in symbols:
                        cur.execute(
                            "INSERT INTO kb_symbols (name, kind, signature, source_path, language, arity) "
                            "VALUES (%s, %s, %s, %s, %s, %s) "
                            "ON CONFLICT (source_path, name) DO UPDATE SET kind = EXCLUDED.kind, "
                            "signature = EXCLUDED.signature, language = EXCLUDED.language, "
                            "arity = EXCLUDED.arity",
                            (
                                symbol["name"],
                                symbol["kind"],
                                symbol["signature"],
                                source_path,
                                symbol["language"],
                                symbol["arity"],
                            ),
                        )
                        written += 1
                cur.execute("SELECT DISTINCT source_path FROM kb_symbols")
                existing = [row[0] for row in cur.fetchall()]
                current = {_norm(path) for path in files}
                for source_path in existing:
                    if source_path in current:
                        continue
                    if any(_under(source_path, root) for root in roots) and not Path(source_path).exists():
                        cur.execute("DELETE FROM kb_symbols WHERE source_path = %s", (source_path,))
        return written
    except Exception as exc:
        logger.warning("index_symbols failed: %s", exc)
        return 0


def _fetch_symbols() -> dict[str, int | None]:
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT name, arity FROM kb_symbols")
            return {row[0]: row[1] for row in cur.fetchall()}


def _suggest(name: str, names: list[str]) -> str | None:
    matches = difflib.get_close_matches(name, names, n=1, cutoff=0.6)
    return matches[0] if matches else None


def _is_internal_module(spec: str) -> bool:
    return spec.startswith((".", "/", "@/"))


def _ts_imports(line: str, line_no: int, symbols: dict, names: list[str], unknown: list) -> int:
    if "import" not in line or "from" not in line:
        return 0
    match = _IMPORT_FROM.search(line)
    if not match or not _is_internal_module(match.group(1)):
        return 0
    imported: list[str] = []
    named = _NAMED_IMPORT.search(line)
    if named:
        for part in named.group(1).split(","):
            token = part.strip().replace("type ", "", 1).strip()
            if token:
                imported.append(token.split(" as ")[0].strip())
    namespace = _NS_IMPORT.search(line)
    if namespace:
        imported.append(namespace.group(1))
    default = _DEFAULT_IMPORT.match(line)
    if default:
        imported.append(default.group(1))
    for name in imported:
        if name not in symbols:
            unknown.append(UnknownSymbol(symbol=name, line=line_no, suggestion=_suggest(name, names)))
    return len(imported)


def _py_imports(line: str, line_no: int, symbols: dict, names: list[str], unknown: list) -> int:
    match = _PY_REL_IMPORT.match(line) or _PY_REL_DOT_IMPORT.match(line)
    if not match:
        return 0
    checked = 0
    for part in match.group(2).split(","):
        name = part.strip().replace("(", "").split(" as ")[0].strip()
        if not name or name == "*":
            continue
        checked += 1
        if name.isupper():
            continue
        if name not in symbols:
            unknown.append(UnknownSymbol(symbol=name, line=line_no, suggestion=_suggest(name, names)))
    return checked


def _calls(lines: list[str], symbols: dict, mismatches: list) -> int:
    checked = 0
    for line_no, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith(("import ", "from ", "def ", "class ", "function ", "export function ")):
            continue
        for match in _CALL.finditer(line):
            name = match.group(1)
            if name not in symbols or symbols[name] is None:
                continue
            got = _args_at(line, match.end() - 1)
            if got is None:
                continue
            checked += 1
            expected = int(symbols[name])
            if got != expected:
                mismatches.append(ArityMismatch(symbol=name, line=line_no, expected=expected, got=got))
    return checked


def _analyze(code: str, language: str, symbols: dict[str, int | None]) -> GuardReport:
    lines = code.splitlines()
    names = sorted(symbols)
    unknown: list[UnknownSymbol] = []
    mismatches: list[ArityMismatch] = []
    checked = 0
    for line_no, line in enumerate(lines, 1):
        if language in ("ts", "tsx", "typescript", "javascript", "js", "jsx"):
            checked += _ts_imports(line, line_no, symbols, names, unknown)
        elif language in ("py", "python"):
            checked += _py_imports(line, line_no, symbols, names, unknown)
    checked += _calls(lines, symbols, mismatches)
    return GuardReport(
        ok=not unknown and not mismatches,
        unknown=unknown,
        arity_mismatches=mismatches,
        checked=checked,
    )


def _record_guard(report: GuardReport, session_id: str | None, node: str | None) -> None:
    try:
        with _connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO guard_events (session_id, node, guard, ok, detail) "
                    "VALUES (%s, %s, %s, %s, %s::jsonb)",
                    (session_id, node, "symbols", report.ok, json.dumps(report.model_dump(), default=str)),
                )
    except Exception as exc:
        logger.warning("guard_events insert failed: %s", exc)
    try:
        log_event(session_id or "unknown", "guard", {"guard": "symbols", **report.model_dump()})
    except Exception as exc:
        logger.warning("guard event log failed: %s", exc)


def check_symbols(
    code: str,
    language: str,
    path: str | None = None,
    session_id: str | None = None,
    node: str | None = None,
    index: dict[str, int | None] | None = None,
    workspace: str | None = None,
) -> GuardReport:
    """Report invented imports and wrong arity; never raises.

    The live workspace is authoritative when ``workspace`` is supplied; the
    stored ``kb_symbols`` map is only a fallback. An explicit ``index`` short-
    circuits both for offline or in-memory runs.
    """
    try:
        if index is not None:
            table = dict(index)
        else:
            live = workspace_symbols(workspace) if workspace else {}
            table = live if live else _fetch_symbols()
        report = _analyze(code or "", (language or "").lower(), table)
    except Exception as exc:
        logger.warning("symbol guard unavailable: %s", exc)
        return GuardReport(ok=True, detail="guard unavailable")
    _record_guard(report, session_id, node)
    return report
