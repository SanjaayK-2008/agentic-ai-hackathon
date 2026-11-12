"""Error-signature lessons: record fixes and look them up."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from knowledge import config, kb
from knowledge.trace import prune_trace

logger = logging.getLogger(__name__)

_ERROR_HINT = re.compile(r"(?i)(error|exception|traceback|failed|failure|fatal|panic)")
_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\b")
_BRACKET_TS = re.compile(r"\[\d{2}:\d{2}:\d{2}(?:\.\d+)?\]")
_PATH = re.compile(r"(?:[A-Za-z]:)?[\\/]?(?:[\w.@-]+[\\/])+[\w.@-]+")
_FILE = re.compile(r"\b[\w.@-]+\.(?:py|ts|tsx|js|jsx|java|go|rs|rb|yaml|yml|json|sql|md|css|html)\b")
_LINE_COL = re.compile(r"(?::\d+){1,2}\b")
_LINE_WORDS = re.compile(r"(?i)\b(line|column|col)\s*\d+")
_HEX = re.compile(r"\b0x[0-9a-fA-F]+\b")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")


def _first_error_line(trace: str) -> str:
    pruned = prune_trace(trace or "")
    for line in pruned.splitlines():
        if _ERROR_HINT.search(line):
            return line.strip()[:300]
    return next((line.strip()[:300] for line in pruned.splitlines() if line.strip()), "")


def _normalize(line: str) -> str:
    text = _BRACKET_TS.sub("<TS>", line)
    text = _TIMESTAMP.sub("<TS>", text)
    text = _PATH.sub("<PATH>", text)
    text = _FILE.sub("<FILE>", text)
    text = _LINE_WORDS.sub("", text)
    text = _LINE_COL.sub("", text)
    text = _HEX.sub("<ADDR>", text)
    text = _QUOTED.sub("<STR>", text)
    return re.sub(r"\s+", " ", text).strip()


def error_signature(trace: str) -> str:
    """Stable 12-hex signature of the first error line."""
    normalized = _normalize(_first_error_line(trace))
    if not normalized:
        return ""
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]


def _as_lesson(item: Any) -> dict[str, Any]:
    content = getattr(item, "content", "")
    if isinstance(content, dict):
        return content
    try:
        parsed = json.loads(content)
    except Exception:
        return {"fix": str(content)}
    return parsed if isinstance(parsed, dict) else {"fix": str(content)}


def record_lesson(
    trace: str,
    fix_summary: str,
    files: list[str] | None,
    session_id: str,
) -> bool:
    """Upsert a lesson for the trace signature; never raises."""
    try:
        signature = error_signature(trace or "")
        if not signature:
            return False

        times_seen = 1
        previous_error = _first_error_line(trace or "")
        previous_fix = ""
        try:
            existing = kb.read(key=signature, kinds=["lesson"]).items
        except Exception:
            existing = []
        if existing:
            previous = _as_lesson(existing[0])
            times_seen = int(previous.get("times_seen") or 0) + 1
            previous_error = str(previous.get("error") or previous_error)
            previous_fix = str(previous.get("fix") or "")

        newest_fix = (fix_summary or "").strip()
        payload = {
            "signature": signature,
            "error": previous_error,
            "fix": (newest_fix or previous_fix)[:400],
            "files": list(files or []),
            "times_seen": times_seen,
            "last_seen": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        return bool(
            kb.write(
                "lesson",
                signature,
                payload,
                metadata={"session_id": session_id},
                actor="tool",
            )
        )
    except Exception as exc:
        logger.warning("record_lesson failed: %s", exc)
        return False


def lookup_lessons(trace: str, k: int = config.LESSON_TOP_K) -> list[dict[str, Any]]:
    """Exact signature match, then lexical fallback; never raises."""
    try:
        if not trace or not str(trace).strip():
            return []
        signature = error_signature(trace)
        rows = [_as_lesson(item) for item in kb.read(key=signature, kinds=["lesson"]).items]
        if not rows:
            line = _first_error_line(trace)
            if line:
                rows = [_as_lesson(item) for item in kb.read(query=line, kinds=["lesson"]).items]
        return rows[: max(1, int(k))]
    except Exception as exc:
        logger.warning("lookup_lessons failed: %s", exc)
        return []
