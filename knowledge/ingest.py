import argparse
import hashlib
import logging
import os
from pathlib import Path
import sys
from typing import List, Optional

try:
    from knowledge.config import DATABASE_URL, EMBED_MODEL, MAX_CHUNKS, MAX_FILE_BYTES, MAX_FILES
except ImportError:
    from .config import DATABASE_URL, EMBED_MODEL, MAX_CHUNKS, MAX_FILE_BYTES, MAX_FILES

try:
    from knowledge.db import get_conn
except ImportError:
    from .db import get_conn

try:
    from knowledge.chunker import chunk_file
except ImportError:
    from .chunker import chunk_file

logger = logging.getLogger("knowledge.ingest")
_embed_model = None
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def get_embed_model():
    global _embed_model
    if _embed_model is None:
        from sentence_transformers import SentenceTransformer
        _embed_model = SentenceTransformer(EMBED_MODEL)
    return _embed_model


def embed(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    embeddings = get_embed_model().encode(texts, batch_size=16, normalize_embeddings=True)
    return [e.tolist() if hasattr(e, "tolist") else list(e) for e in embeddings]


def embed_query(q: str) -> List[float]:
    return embed([f"{BGE_QUERY_PREFIX}{q}"])[0]


def init_schema(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS file_sha (source_path TEXT PRIMARY KEY, sha256 TEXT NOT NULL);")
    conn.commit()


def ingest(corpus_path: Path | str, reset: bool = False) -> None:
    base = Path(corpus_path).resolve()
    if not base.exists():
        logger.error("Corpus directory does not exist: %s", base)
        return

    files_seen, files_skipped, files_updated = 0, 0, 0
    chunks_written, chunks_deleted = 0, 0

    with get_conn() as conn:
        try:
            from pgvector.psycopg import register_vector
            register_vector(conn)
        except Exception:
            pass

        init_schema(conn)

        if reset:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM chunks;")
                cur.execute("DELETE FROM file_sha;")
            conn.commit()
            logger.info("Database reset: cleared chunks and file_sha")

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM chunks;")
            row = cur.fetchone()
            total_chunks = row[0] if row else 0

        seen_paths = set()

        for root_dir, _, filenames in os.walk(base):
            for fname in sorted(filenames):
                if files_seen >= MAX_FILES or total_chunks >= MAX_CHUNKS:
                    break
                file_path = Path(root_dir) / fname
                if file_path.is_symlink():
                    continue
                try:
                    res = file_path.resolve()
                    if not res.is_relative_to(base):
                        continue
                except (ValueError, RuntimeError):
                    continue

                files_seen += 1
                try:
                    if file_path.stat().st_size > MAX_FILE_BYTES:
                        files_skipped += 1
                        continue
                    raw_bytes = file_path.read_bytes()
                    text = raw_bytes.decode("utf-8")
                except (UnicodeDecodeError, OSError):
                    files_skipped += 1
                    continue

                rel_str = str(file_path.relative_to(base)).replace("\\", "/")
                seen_paths.add(rel_str)
                f_sha = hashlib.sha256(raw_bytes).hexdigest()

                with conn.cursor() as cur:
                    cur.execute("SELECT sha256 FROM file_sha WHERE source_path = %s;", (rel_str,))
                    ex = cur.fetchone()
                    if ex and ex[0] == f_sha:
                        files_skipped += 1
                        continue

                file_chunks = chunk_file(rel_str, text)
                if not file_chunks:
                    continue

                avail = MAX_CHUNKS - total_chunks
                if avail <= 0:
                    break
                if len(file_chunks) > avail:
                    file_chunks = file_chunks[:avail]

                vectors = embed([c["content"] for c in file_chunks])

                with conn.cursor() as cur:
                    for c, v in zip(file_chunks, vectors):
                        v_param = f"[{','.join(str(x) for x in v)}]"
                        cur.execute(
                            """
                            INSERT INTO chunks (source_path, chunk_index, kind, content, embedding)
                            VALUES (%s, %s, %s, %s, %s)
                            ON CONFLICT (source_path, chunk_index)
                            DO UPDATE SET kind = EXCLUDED.kind, content = EXCLUDED.content, embedding = EXCLUDED.embedding;
                            """,
                            (rel_str, c["chunk_index"], c["kind"], c["content"], v_param),
                        )
                    chunks_written += len(file_chunks)
                    total_chunks += len(file_chunks)

                    cur.execute("DELETE FROM chunks WHERE source_path = %s AND chunk_index >= %s;", (rel_str, len(file_chunks)))
                    chunks_deleted += cur.rowcount
                    cur.execute(
                        """
                        INSERT INTO file_sha (source_path, sha256) VALUES (%s, %s)
                        ON CONFLICT (source_path) DO UPDATE SET sha256 = EXCLUDED.sha256;
                        """,
                        (rel_str, f_sha),
                    )
                conn.commit()
                files_updated += 1

        with conn.cursor() as cur:
            cur.execute("SELECT source_path FROM file_sha;")
            for (db_file,) in cur.fetchall():
                if db_file not in seen_paths:
                    cur.execute("DELETE FROM chunks WHERE source_path = %s;", (db_file,))
                    chunks_deleted += cur.rowcount
                    cur.execute("DELETE FROM file_sha WHERE source_path = %s;", (db_file,))
        conn.commit()

    logger.info(
        "Ingest complete. files seen=%d, skipped=%d, updated=%d | chunks written=%d, deleted=%d",
        files_seen, files_skipped, files_updated, chunks_written, chunks_deleted
    )


def ingest_files(file_paths: list, base: Path | None = None) -> None:
    if base is None:
        base = Path.cwd().resolve()
    else:
        base = Path(base).resolve()

    files_seen, files_skipped, files_updated = 0, 0, 0
    chunks_written, chunks_deleted = 0, 0

    with get_conn() as conn:
        try:
            from pgvector.psycopg import register_vector
            register_vector(conn)
        except Exception:
            pass

        init_schema(conn)

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM chunks;")
            row = cur.fetchone()
            total_chunks = row[0] if row else 0

        for raw_path in file_paths:
            if total_chunks >= MAX_CHUNKS:
                break
            file_path = Path(raw_path)
            if not file_path.is_absolute():
                file_path = base / file_path
            if file_path.is_symlink():
                files_skipped += 1
                continue
            try:
                res = file_path.resolve()
                if not res.is_relative_to(base):
                    files_skipped += 1
                    continue
            except (ValueError, RuntimeError):
                files_skipped += 1
                continue

            files_seen += 1
            try:
                if file_path.stat().st_size > MAX_FILE_BYTES:
                    files_skipped += 1
                    continue
                raw_bytes = file_path.read_bytes()
                text = raw_bytes.decode("utf-8")
            except (UnicodeDecodeError, OSError):
                files_skipped += 1
                continue

            try:
                rel_str = str(file_path.resolve().relative_to(base)).replace("\\", "/")
            except ValueError:
                rel_str = str(file_path).replace("\\", "/")

            f_sha = hashlib.sha256(raw_bytes).hexdigest()

            with conn.cursor() as cur:
                cur.execute("SELECT sha256 FROM file_sha WHERE source_path = %s;", (rel_str,))
                ex = cur.fetchone()
                if ex and ex[0] == f_sha:
                    files_skipped += 1
                    continue

            file_chunks = chunk_file(rel_str, text)
            if not file_chunks:
                continue

            avail = MAX_CHUNKS - total_chunks
            if avail <= 0:
                break
            if len(file_chunks) > avail:
                file_chunks = file_chunks[:avail]

            vectors = embed([c["content"] for c in file_chunks])

            with conn.cursor() as cur:
                for c, v in zip(file_chunks, vectors):
                    v_param = f"[{','.join(str(x) for x in v)}]"
                    cur.execute(
                        """
                        INSERT INTO chunks (source_path, chunk_index, kind, content, embedding)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (source_path, chunk_index)
                        DO UPDATE SET kind = EXCLUDED.kind, content = EXCLUDED.content, embedding = EXCLUDED.embedding;
                        """,
                        (rel_str, c["chunk_index"], c["kind"], c["content"], v_param),
                    )
                chunks_written += len(file_chunks)
                total_chunks += len(file_chunks)

                cur.execute("DELETE FROM chunks WHERE source_path = %s AND chunk_index >= %s;", (rel_str, len(file_chunks)))
                chunks_deleted += cur.rowcount
                cur.execute(
                    """
                    INSERT INTO file_sha (source_path, sha256) VALUES (%s, %s)
                    ON CONFLICT (source_path) DO UPDATE SET sha256 = EXCLUDED.sha256;
                    """,
                    (rel_str, f_sha),
                )
            conn.commit()
            files_updated += 1

    logger.info(
        "ingest_files complete. seen=%d, skipped=%d, updated=%d | chunks written=%d, deleted=%d",
        files_seen, files_skipped, files_updated, chunks_written, chunks_deleted,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    parser = argparse.ArgumentParser(description="Ingest corpus into vector database.")
    parser.add_argument("--path", type=Path, help="Path to corpus directory")
    parser.add_argument("--files", nargs="+", type=str, help="Specific files to ingest")
    parser.add_argument("--reset", action="store_true", help="Reset all chunks before ingest")
    parser.add_argument("--index", action="store_true", help="Index project symbols into kb_symbols")
    args = parser.parse_args()

    if args.files:
        ingest_files(args.files)
        if args.index:
            from knowledge.guards.symbols import index_symbols

            logger.info("Symbols indexed: %d", index_symbols(args.files))
    elif args.path:
        ingest(args.path, reset=args.reset)
        if args.index:
            from knowledge.guards.symbols import index_symbols

            logger.info("Symbols indexed: %d", index_symbols([args.path]))
    else:
        logger.error("Either --path or --files must be provided.")
        sys.exit(1)


if __name__ == "__main__":
    main()
