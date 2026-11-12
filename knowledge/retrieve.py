import argparse
import logging
from pathlib import Path
import re
import sys
import time
from typing import Dict, List, Optional, Set, Tuple

try:
    from knowledge.config import CANDIDATES, CONTEXT_TOKEN_CAP, RRF_K, TOP_K, TOP_N
    from knowledge.contracts import Chunk, ContextResult
    from knowledge.db import get_conn
    from knowledge.ingest import embed_query
    from knowledge.rerank import rerank
except ImportError:
    from .config import CANDIDATES, CONTEXT_TOKEN_CAP, RRF_K, TOP_K, TOP_N
    from .contracts import Chunk, ContextResult
    from .db import get_conn
    from .ingest import embed_query
    from .rerank import rerank

logger = logging.getLogger("knowledge.retrieve")


def _row_to_chunk(row: tuple) -> Chunk:
    p, idx, kind, content = row[0], row[1], row[2], row[3]
    m = re.match(r"^File:\s*.*?\s*\|\s*Symbol:\s*([^\n\r]+)", content)
    return {
        "source_path": p, "chunk_index": idx, "kind": kind, "content": content,
        "token_count": len(content) // 4,
        "metadata": {"file_name": Path(p).name, "symbol": m.group(1).strip() if m else ""},
    }


def search_vector(query: str, limit: int, kinds: Optional[List[str]] = None) -> List[Chunk]:
    vec = embed_query(query)
    v_param = f"[{','.join(str(x) for x in vec)}]"
    with get_conn() as conn:
        with conn.cursor() as cur:
            if kinds:
                cur.execute("SELECT source_path, chunk_index, kind, content FROM chunks WHERE kind = ANY(%s) ORDER BY embedding <=> %s::vector ASC LIMIT %s;", (list(kinds), v_param, limit))
            else:
                cur.execute("SELECT source_path, chunk_index, kind, content FROM chunks ORDER BY embedding <=> %s::vector ASC LIMIT %s;", (v_param, limit))
            return [_row_to_chunk(r) for r in cur.fetchall()]


def search_fts(query: str, limit: int, kinds: Optional[List[str]] = None) -> List[Chunk]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            try:
                if kinds:
                    cur.execute(
                        "SELECT source_path, chunk_index, kind, content FROM chunks WHERE to_tsvector('english', content) @@ websearch_to_tsquery('english', %s) AND kind = ANY(%s) ORDER BY ts_rank_cd(to_tsvector('english', content), websearch_to_tsquery('english', %s)) DESC LIMIT %s;",
                        (query, list(kinds), query, limit),
                    )
                else:
                    cur.execute(
                        "SELECT source_path, chunk_index, kind, content FROM chunks WHERE to_tsvector('english', content) @@ websearch_to_tsquery('english', %s) ORDER BY ts_rank_cd(to_tsvector('english', content), websearch_to_tsquery('english', %s)) DESC LIMIT %s;",
                        (query, query, limit),
                    )
                return [_row_to_chunk(r) for r in cur.fetchall()]
            except Exception as exc:
                logger.warning("FTS query failed (%s)", exc)
                return []


def search(query: str, k: Optional[int] = None, kinds: Optional[List[str]] = None, mode: str = "hybrid") -> List[Chunk]:
    limit = k or TOP_K
    if mode == "vector":
        return search_vector(query, limit, kinds)
    if mode == "hybrid_rerank":
        candidates = search(query, k=CANDIDATES, kinds=kinds, mode="hybrid")
        return rerank(query, candidates, top_n=k or TOP_N)
    v_chunks, f_chunks = search_vector(query, 30, kinds), search_fts(query, 30, kinds)
    scores: Dict[Tuple[str, int], float] = {}
    chunk_map: Dict[Tuple[str, int], Chunk] = {}
    for r, c in enumerate(v_chunks, 1):
        key = (c["source_path"], c["chunk_index"])
        chunk_map[key] = c
        scores[key] = scores.get(key, 0.0) + (1.0 / (RRF_K + r))
    for r, c in enumerate(f_chunks, 1):
        key = (c["source_path"], c["chunk_index"])
        chunk_map[key] = c
        scores[key] = scores.get(key, 0.0) + (1.0 / (RRF_K + r))
    ranked = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
    return [chunk_map[k] for k in ranked[:limit]]


def assemble_context(task: str, kinds: Optional[List[str]] = None, mode: str = "hybrid_rerank") -> ContextResult:
    t0 = time.perf_counter()
    chunks = search(task, k=TOP_N, kinds=kinds, mode=mode)
    header, footer = "--- MANDATORY REPOSITORY DESIGN CONTRACTS ---\n", "--- END CONTRACTS ---"
    seen: Set[Tuple[str, int]] = set()
    files, inc_chunks, blocks, cur_tokens = [], [], [], (len(header) + len(footer) + 1) // 4
    for c in chunks:
        key = (c.get("source_path", ""), c.get("chunk_index", 0))
        if key in seen:
            continue
        seen.add(key)
        src = c.get("source_path") or c.get("metadata", {}).get("file_name", "unknown")
        block = f"// Source: {src}\n{c['content']}"
        b_tokens = len(block) // 4
        if cur_tokens + b_tokens > CONTEXT_TOKEN_CAP:
            if not blocks:
                avail = max(0, (CONTEXT_TOKEN_CAP - cur_tokens) * 4 - len(f"// Source: {src}\n"))
                blocks.append(f"// Source: {src}\n{c['content'][:avail]}")
                inc_chunks.append(c)
                if src not in files:
                    files.append(src)
            break
        blocks.append(block)
        inc_chunks.append(c)
        cur_tokens += b_tokens
        if src not in files:
            files.append(src)
    ctx = f"{header}" + "\n".join(blocks) + f"\n{footer}" if blocks else f"{header}{footer}"
    return ContextResult(context=ctx, files=files, chunks=inc_chunks, latency_ms=(time.perf_counter() - t0) * 1000.0, token_count=len(ctx) // 4)


def main() -> None:
    p = argparse.ArgumentParser(description="Retrieve context contracts for a task.")
    p.add_argument("task", type=str, help="Task description")
    p.add_argument("--mode", type=str, default="hybrid_rerank", choices=["hybrid_rerank", "hybrid", "vector"])
    args = p.parse_args()
    res = assemble_context(args.task, mode=args.mode)
    print(f"Files: {', '.join(res.files)}")
    print(res.context)


if __name__ == "__main__":
    main()
