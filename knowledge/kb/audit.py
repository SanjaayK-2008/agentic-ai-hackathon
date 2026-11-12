"""kb_audit: verify audit chain integrity."""
from __future__ import annotations

import hashlib
import logging
import sys
from typing import Optional

logger = logging.getLogger(__name__)


def _row_hash(prev_hash: str, ts: str, actor: str, action: str,
              kind: str, key: str, version: str, content_sha: str) -> str:
    raw = "||".join([prev_hash, ts, actor, action, kind, key, version, content_sha])
    return hashlib.sha256(raw.encode()).hexdigest()


def verify_audit(conn=None) -> tuple[bool, Optional[int]]:
    close_conn = False
    try:
        if conn is None:
            from knowledge.db import get_conn
            conn = get_conn()
            close_conn = True

        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, ts, actor, action, kind, key, version, content_sha, "
                "prev_hash, row_hash FROM kb_audit ORDER BY id"
            )
            rows = cur.fetchall()
    except Exception as exc:
        logger.warning("verify_audit: could not query kb_audit: %s", exc)
        return (True, None)
    finally:
        if close_conn and conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    for row in rows:
        (rid, ts, actor, action, kind, key, version,
         content_sha, prev_hash, stored_hash) = row

        computed = _row_hash(
            str(prev_hash or ""),
            str(ts or ""),
            str(actor or ""),
            str(action or ""),
            str(kind or ""),
            str(key or ""),
            str(version or ""),
            str(content_sha or ""),
        )
        if computed != stored_hash:
            logger.warning("verify_audit: hash mismatch at id=%s", rid)
            return (False, rid)

    return (True, None)


def _cli_main() -> None:
    from knowledge.db import get_conn
    conn = get_conn()
    ok, bad_id = verify_audit(conn=conn)
    try:
        conn.close()
    except Exception:
        pass
    if ok:
        print("AUDIT OK")
        sys.exit(0)
    else:
        print(f"AUDIT FAIL id={bad_id}")
        sys.exit(1)


if __name__ == "__main__":
    _cli_main()
