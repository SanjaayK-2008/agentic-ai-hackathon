-- Migration 004: innovation tables (symbols, guards, DLQ, outcomes, event log)

CREATE TABLE IF NOT EXISTS kb_symbols (
    id          bigserial PRIMARY KEY,
    name        text NOT NULL,
    kind        text,
    signature   text,
    source_path text,
    language    text,
    arity       int,
    created_at  timestamptz DEFAULT now(),
    UNIQUE (source_path, name)
);

CREATE INDEX IF NOT EXISTS kb_symbols_name_idx ON kb_symbols (name);

CREATE TABLE IF NOT EXISTS guard_events (
    id         bigserial PRIMARY KEY,
    session_id text,
    node       text,
    guard      text,
    ok         boolean,
    detail     jsonb,
    ts         timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS guard_events_session_idx ON guard_events (session_id);

CREATE TABLE IF NOT EXISTS dlq_packets (
    packet_id  uuid PRIMARY KEY,
    ticket_id  text,
    session_id text,
    reason     text,
    payload    jsonb NOT NULL,
    notified   boolean DEFAULT false,
    created_at timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS dlq_packets_session_idx ON dlq_packets (session_id);

CREATE TABLE IF NOT EXISTS route_outcomes (
    id          bigserial PRIMARY KEY,
    session_id  text,
    ticket_id   text,
    node        text,
    task_text   text,
    model       text,
    p_hard      real,
    threshold   real,
    model_hash  text,
    retries     int DEFAULT 0,
    final_state text CHECK (final_state IN ('pass', 'fail', 'escalated')),
    cost_usd    real,
    ts          timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS route_outcomes_session_idx ON route_outcomes (session_id);

CREATE TABLE IF NOT EXISTS session_events (
    id         bigserial PRIMARY KEY,
    session_id text NOT NULL,
    seq        int NOT NULL,
    type       text NOT NULL,
    payload    jsonb NOT NULL,
    ts         timestamptz DEFAULT now(),
    UNIQUE (session_id, seq)
);
