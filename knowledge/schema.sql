CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chunks (
    id SERIAL PRIMARY KEY,
    source_path TEXT NOT NULL,
    chunk_index INT NOT NULL,
    kind TEXT,
    content TEXT,
    embedding vector(384),
    UNIQUE (source_path, chunk_index)
);

CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw_idx
ON chunks USING hnsw (embedding vector_cosine_ops);
