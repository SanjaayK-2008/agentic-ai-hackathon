"""One deterministic symbol extractor shared by the guard and the assembler.

Pure module: no database, knowledge-base, event, HTTP or LLM imports.
"""
from __future__ import annotations

import ast
import logging
import os
import re
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

TS_SUFFIXES = {".ts", ".tsx", ".js", ".jsx"}
OPENAPI_NAMES = {"openapi.yaml", "openapi.yml"}
CODE_SUFFIXES = TS_SUFFIXES | {".py"}
HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}

_TS_SYMBOL = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?P<kind>function|const|class|interface|type)\s+"
    r"(?P<name>[A-Za-z_$][\w$]*)"
)


def count_args(inner: str) -> int:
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


def args_at(text: str, open_index: int) -> int | None:
    depth = 0
    for index in range(open_index, len(text)):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return count_args(text[open_index + 1 : index])
    return None


def ts_symbols(text: str) -> list[dict[str, Any]]:
    symbols = []
    for line in text.splitlines():
        match = _TS_SYMBOL.match(line)
        if not match:
            continue
        kind, name = match.group("kind"), match.group("name")
        arity = None
        remainder = line[match.end() :]
        if kind == "function" and "(" in remainder:
            arity = args_at(remainder, remainder.index("("))
        elif kind == "const":
            arrow = re.search(r"=\s*(?:async\s*)?\(", remainder)
            if arrow:
                arity = args_at(remainder, arrow.end() - 1)
        signature = line.strip()[:300]
        if kind in ("function", "const") and "(" in signature:
            signature = signature.split("{")[0].strip()
        symbols.append({"name": name, "kind": kind, "signature": signature, "arity": arity, "language": "ts"})
    return symbols


def py_symbols(text: str) -> list[dict[str, Any]]:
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


def openapi_symbols(text: str) -> list[dict[str, Any]]:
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
        if current_path and method_match and method_match.group(2) in HTTP_METHODS:
            if len(method_match.group(1)) > path_indent:
                name = f"{method_match.group(2).upper()} {current_path}"
                symbols.append(
                    {"name": name, "kind": "endpoint", "signature": name, "arity": None, "language": "yaml"}
                )
    return symbols


def is_code_file(path: str | Path) -> bool:
    candidate = Path(path)
    return candidate.suffix.lower() in CODE_SUFFIXES or candidate.name.lower() in OPENAPI_NAMES


def extract_symbols(path: str | Path, text: str) -> list[dict[str, Any]]:
    """Extract exported symbols from TS/TSX, Python or OpenAPI text; never raises."""
    try:
        candidate = Path(path)
        if candidate.name.lower() in OPENAPI_NAMES:
            return openapi_symbols(text)
        suffix = candidate.suffix.lower()
        if suffix == ".py":
            return py_symbols(text)
        if suffix in TS_SUFFIXES:
            return ts_symbols(text)
    except Exception as exc:
        logger.warning("symbol extraction skipped %s: %s", path, exc)
    return []


def extract_file_symbols(path: str | Path) -> list[dict[str, Any]]:
    try:
        candidate = Path(path)
        return extract_symbols(candidate, candidate.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("symbol extraction skipped %s: %s", path, exc)
        return []


def _workspace_files(workspace: Path, max_files: int) -> list[Path]:
    files: list[Path] = []
    for root, dirs, names in os.walk(workspace):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            candidate = Path(root) / name
            if is_code_file(candidate):
                files.append(candidate)
                if len(files) >= max_files:
                    return files
    return files


def workspace_symbols(workspace: str | Path | None, max_files: int = 200) -> dict[str, int | None]:
    """Live workspace map; empty when the workspace is missing or unreadable."""
    if not workspace:
        return {}
    try:
        root = Path(workspace)
        if not root.is_dir():
            return {}
        table: dict[str, int | None] = {}
        for path in _workspace_files(root, max_files):
            for symbol in extract_file_symbols(path):
                table.setdefault(symbol["name"], symbol.get("arity"))
        return table
    except Exception as exc:
        logger.warning("workspace symbol scan failed (%s); using stored index", exc)
        return {}


def iter_code_files(paths: Iterable[str | Path]) -> tuple[list[Path], list[Path]]:
    """Files and roots for an indexing run; deterministic order."""
    files: list[Path] = []
    roots: list[Path] = []
    for raw in paths:
        path = Path(raw)
        roots.append(path)
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and is_code_file(child):
                    files.append(child)
        elif path.is_file():
            files.append(path)
    return files, roots
