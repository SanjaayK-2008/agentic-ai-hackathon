"""Symbol index and hallucinated-reference guard."""
from __future__ import annotations

import ast
import difflib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, Field

from knowledge.events import log_event

logger = logging.getLogger(__name__)

_TS_EXT = {".ts", ".tsx", ".js", ".jsx"}
_OPENAPI_NAMES = {"openapi.yaml", "openapi.yml"}
_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}

_TS_SYMBOL = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?P<kind>function|const|class|interface|type)\s+"
    r"(?P<name>[A-Za-z_$][\w$]*)"
)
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


def _count_args(inner: str) -> int:
    inner = inner.strip()
    if not inner:
        return 0
    depth = 0
    count = 1
    for char in inner:
        if char in "([{<":
            depth += 1
        elif char in ")]}>":
            depth -= 1
        elif char == "," and depth == 0:
            count += 1
    return count


def _args_at(text: str, open_index: int) -> int | None:
    depth = 0
    for index in range(open_index, len(text)):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return _count_args(text[open_index + 1:index])
    return None


def _ts_symbols(text: str) -> list[dict[str, Any]]:
    symbols = []
    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = _TS_SYMBOL.match(line)
        if not match:
            continue
        kind, name = match.group("kind"), match.group("name")
        arity = None
        remainder = line[match.end():]
        if kind == "function" and "(" in remainder:
            arity = _args_at(remainder, remainder.index("("))
        elif kind == "const":
            arrow = re.search(r"=\s*(?:async\s*)?\(", remainder)
            if arrow:
                arity = _args_at(remainder, arrow.end() - 1)
        signature = line.strip()[:300]
        if kind in ("function", "const") and "(" in signature:
            signature = signature.split("{")[0].strip()
        symbols.append(
            {"name": name, "kind": kind, "signature": signature, "arity": arity, "language": "ts"}
        )
    return symbols


def _py_symbols(text: str) -> list[dict[str, Any]]:
    tree = ast.parse(text)
    symbols = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [arg.arg for arg in node.args.posonlyargs + node.args.args]
            if args and args[0] in ("self", "cls"):
                args = args[1:]
            symbols.append(
                {
                    "name": node.name,
                    "kind": "function",
                    "signature": f"def {node.name}({', '.join(args)})",
                    "arity": len(args),
                    "language": "py",
                }
            )
        elif isinstance(node, ast.ClassDef):
            symbols.append(
                {
                    "name": node.name,
                    "kind": "class",
                    "signature": f"class {node.name}",
                    "arity": None,
                    "language": "py",
                }
            )
    return symbols


def _openapi_symbols(text: str) -> list[dict[str, Any]]:
    symbols = []
    current_path = None
    path_indent = 0
    for line in text.splitlines():
        path_match = re.match(r"^(\s*)(/[^\s:]+):\s*$", line)
        if path_match:
            current_path = path_match.group(2)
            path_indent = len(path_match.group(1))
            continue
        method_match = re.match(r"^(\s+)([a-z]+):\s*$", line)
        if current_path and method_match and method_match.group(2) in _METHODS:
            if len(method_match.group(1)) > path_indent:
                name = f"{method_match.group(2).upper()} {current_path}"
                symbols.append(
                    {"name": name, "kind": "endpoint", "signature": name, "arity": None, "language": "yaml"}
                )
    return symbols


def _parse_file(path: Path, text: str) -> list[dict[str, Any]]:
    if path.name.lower() in _OPENAPI_NAMES:
        return _openapi_symbols(text)
    suffix = path.suffix.lower()
    if suffix == ".py":
        return _py_symbols(text)
    if suffix in _TS_EXT:
        return _ts_symbols(text)
    return []


def _collect_files(paths: Iterable[str | Path]) -> tuple[list[Path], list[Path]]:
    files: list[Path] = []
    roots: list[Path] = []
    for raw in paths:
        path = Path(raw)
        roots.append(path)
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and (child.suffix.lower() in _TS_EXT or child.suffix.lower() == ".py" or child.name.lower() in _OPENAPI_NAMES):
                    files.append(child)
        elif path.is_file():
            files.append(path)
    return files, roots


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
                parsed[_norm(path)] = _parse_file(path, path.read_text(encoding="utf-8"))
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
) -> GuardReport:
    """Report invented imports and wrong arity; never raises.

    An explicit index can be supplied for offline or in-memory runs.
    """
    try:
        table = dict(index) if index is not None else _fetch_symbols()
        report = _analyze(code or "", (language or "").lower(), table)
    except Exception as exc:
        logger.warning("symbol guard unavailable: %s", exc)
        return GuardReport(ok=True, detail="guard unavailable")
    _record_guard(report, session_id, node)
    return report
