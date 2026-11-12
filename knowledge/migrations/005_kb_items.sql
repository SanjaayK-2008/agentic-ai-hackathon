-- Migration 005: typed knowledge store backing kb.read / kb.write

CREATE TABLE IF NOT EXISTS kb_items (
    id         bigserial PRIMARY KEY,
    kind       text NOT NULL,
    key        text NOT NULL,
    content    text NOT NULL,
    metadata   jsonb NOT NULL DEFAULT '{}'::jsonb,
    version    int NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (kind, key)
);

CREATE INDEX IF NOT EXISTS kb_items_kind_idx ON kb_items (kind);
