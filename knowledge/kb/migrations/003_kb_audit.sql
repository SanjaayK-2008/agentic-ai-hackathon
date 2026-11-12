-- Migration 003: kb_audit append-only audit table

CREATE TABLE IF NOT EXISTS kb_audit (
    id          bigserial PRIMARY KEY,
    ts          timestamptz DEFAULT now(),
    actor       text,
    action      text CHECK (action IN ('write', 'reject')),
    kind        text,
    key         text,
    version     int,
    content_sha text,
    prev_hash   text,
    row_hash    text NOT NULL
);

CREATE OR REPLACE FUNCTION kb_audit_append_only()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'kb_audit is append-only: UPDATE not allowed';
    ELSIF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'kb_audit is append-only: DELETE not allowed';
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_kb_audit_append_only ON kb_audit;

CREATE TRIGGER trg_kb_audit_append_only
BEFORE UPDATE OR DELETE ON kb_audit
FOR EACH ROW EXECUTE FUNCTION kb_audit_append_only();
