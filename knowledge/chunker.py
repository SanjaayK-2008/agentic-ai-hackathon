import os
from pathlib import Path
import re
from typing import List, Tuple

try:
    from knowledge.config import CHUNK_OVERLAP, CHUNK_TOKENS
except (ImportError, AttributeError):
    CHUNK_TOKENS, CHUNK_OVERLAP = int(os.getenv("CHUNK_TOKENS", "400")), int(os.getenv("CHUNK_OVERLAP", "80"))


def get_kind(path: Path) -> str:
    m = {"ui": "component", "style": "style_guide", "api": "api_contract", "backend": "sample_code"}
    return next((m[p.lower()] for p in path.parts if p.lower() in m), "document")


def get_language(path: Path) -> str:
    m = {".md": "markdown", ".ts": "typescript", ".tsx": "typescript", ".js": "javascript", ".jsx": "javascript", ".yaml": "yaml", ".yml": "yaml", ".py": "python", ".json": "json"}
    return m.get(path.suffix.lower(), path.suffix.lower().lstrip("."))


def _chunk_md(text: str, default_symbol: str) -> List[Tuple[str, str]]:
    blocks, cur_sym, cur_lines, heading_re = [], default_symbol, [], re.compile(r"^(#{1,6}\s+(.+))$")
    for line in text.splitlines(keepends=True):
        m = heading_re.match(line)
        if m:
            if cur_lines:
                blocks.append((cur_sym, "".join(cur_lines)))
                cur_lines = []
            cur_sym = m.group(2).strip()
        cur_lines.append(line)
    if cur_lines:
        blocks.append((cur_sym, "".join(cur_lines)))
    return blocks


def _chunk_code(text: str, default_symbol: str) -> List[Tuple[str, str]]:
    re_decl = re.compile(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function\*?|class|const|let|var|type|interface)\s+([a-zA-Z0-9_$]+)", re.MULTILINE)
    matches = list(re_decl.finditer(text))
    if not matches:
        return [(default_symbol, text)]
    blocks: List[Tuple[str, str]] = []
    if matches[0].start() > 0 and text[:matches[0].start()].strip():
        blocks.append((f"{default_symbol}_header", text[:matches[0].start()]))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        blocks.append((match.group(1), text[match.start():end]))
    return blocks


def _chunk_yaml(text: str, default_symbol: str) -> List[Tuple[str, str]]:
    blocks, cur_path, cur_method, cur_lines = [], None, None, []
    path_re, method_re = re.compile(r"^\s{2}(/\S+):\s*$"), re.compile(r"^\s{4}(get|post|put|delete|patch|options|head|trace):\s*$", re.IGNORECASE)
    for line in text.splitlines(keepends=True):
        pm, mm = path_re.match(line), method_re.match(line)
        if pm:
            cur_path = pm.group(1)
        elif mm and cur_path:
            if cur_lines and cur_method:
                blocks.append((f"{cur_method.upper()} {cur_path}", "".join(cur_lines)))
                cur_lines = []
            cur_method = mm.group(1)
        cur_lines.append(line)
    if cur_lines and cur_path and cur_method:
        blocks.append((f"{cur_method.upper()} {cur_path}", "".join(cur_lines)))
    return blocks or [(default_symbol, text)]


def _split_block(path_str: str, symbol: str, block_text: str, chunk_tokens: int, chunk_overlap: int) -> List[str]:
    prefix = f"File: {path_str} | Symbol: {symbol}"
    raw = f"{prefix}\n{block_text.strip()}"
    if len(raw) // 4 <= chunk_tokens:
        return [raw]
    max_c, overlap_c = chunk_tokens * 4, chunk_overlap * 4
    body_max = max(60, max_c - len(prefix) - 2)
    step = max(1, body_max - min(overlap_c, body_max // 2))
    body, chunks, start = block_text.strip(), [], 0
    while start < len(body):
        end = min(start + body_max, len(body))
        chunks.append(f"{prefix}\n{body[start:end]}")
        if end >= len(body):
            break
        start += step
    return chunks


def chunk_file(path: str | Path, text: str) -> List[dict]:
    p = Path(path)
    path_str, ext = str(p).replace("\\", "/"), p.suffix.lower()
    if ext == ".md":
        blocks = _chunk_md(text, p.stem)
    elif ext in {".ts", ".tsx", ".js", ".jsx"}:
        blocks = _chunk_code(text, p.stem)
    elif ext in {".yaml", ".yml"}:
        blocks = _chunk_yaml(text, p.stem)
    else:
        blocks = [(p.stem, text)]

    chunks: List[dict] = []
    chunk_idx = 0
    for symbol, block_text in blocks:
        if not block_text.strip():
            continue
        for content in _split_block(path_str, symbol, block_text, CHUNK_TOKENS, CHUNK_OVERLAP):
            chunks.append({
                "content": content,
                "chunk_index": chunk_idx,
                "kind": get_kind(p),
                "token_count": len(content) // 4,
                "metadata": {"file_name": p.name, "language": get_language(p), "symbol": symbol},
            })
            chunk_idx += 1
    return chunks
