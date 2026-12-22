# HANDOFF

## Status
All knowledge-layer phases and the runnable orchestrator/API are implemented. There are no LLM calls in new
code; the orchestrator simulates proposals deterministically. The repository is initialized with git, and
`docs/REPAIR_REPORT.md` reports 47/47 items DONE with 0 unresolved cross-file imports.

## Run it
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r knowledge/requirements.txt
docker compose -f knowledge/docker-compose.yml up -d pgvector
python scripts/init_db.py
python -m knowledge.ingest --path knowledge/corpus --reset --index
python -m knowledge.router.train            # writes router/model.joblib + metrics.json
python -m knowledge.api                 # dashboard + API at http://127.0.0.1:8000
python scripts/run_pipeline.py "Add a greeting banner to the settings page" --workspace .demo_ws
```

Postgres is optional for the offline paths. `knowledge/db.py` uses a 2s connect timeout plus a 10s offline
circuit breaker, and DB-backed helpers return safe defaults.

## Verified
- `python -m pytest` -> 149 passed (with and without the DB)
- `python scripts/final_check.py` -> 10/10 offline checks
- `python scripts/smoke.py` -> PASSED offline; full init/ingest path when pgvector is up
- `python scripts/doctor.py --strict` -> 17 checks, 0 failed, 0 warnings with pgvector up
- `python knowledge/demo/run_demo.py --scenario all` -> 4 scenarios
- `python scripts/repair_audit.py --sync` -> 47/47 DONE, 203 imports resolved, 0 unresolved
- `python -m knowledge.kb audit` -> AUDIT OK
- `python scripts/make_figures.py` -> 3 figures + captions in `docs/figures/`
- Live API smoke on port 8000: `GET /health`, dashboard `/`, `POST /context`, `POST /route`,
  `POST /guard/symbols`, `POST /pipeline/run`, `GET /pipeline/runs`, `GET /sessions/{id}/replay`,
  `POST /prompt/compile`, `POST /escalate`
- Pipeline paths: happy path 6/6 nodes with `state_ok=true`; hallucination recovers on retry; forced
  failure escalates with `retries_exhausted`

## Architecture
- `knowledge/context/` assembles `<codebase_context>` XML from disk with no DB/kb/events/HTTP/LLM imports
  (enforced by `tests/test_context.py`); project knowledge is appended only when `CONTEXT_USE_KB` is on.
- `knowledge/adapter.py` builds the 11 documented node-input keys; knowledge failure degrades only that block.
- `knowledge/orchestrator.py` runs pm -> architect -> developer -> qa -> security -> devops and emits
  contract-valid state (`original_prompt`, task `id`, `workspace_dir`) so `state_ok` is true.
- `knowledge/api.py` + `knowledge/dashboard.py` expose pipeline, metrics, replay and escalation endpoints.
- Guard/metering/event helpers never raise; failures degrade to safe defaults.

## Known limitations
- Spec targets Python 3.11; local development used 3.12.
- First embedding/rerank use downloads models from Hugging Face; without network it falls back to the
  keyword heuristic and empty context.
- In-memory run registry is process-local; durable history lives in `session_events` / `route_outcomes`.
- `doctor.py` warns when `model.joblib` and router metrics are absent; run
  `python -m knowledge.router.train` to enable the learned router (the heuristic fallback remains active).

## Frozen
`knowledge/contracts.py`, `knowledge/config.py`, `knowledge/db.py` are treated as frozen. `db.py` changed once
to add fail-fast timeouts and the offline circuit breaker.
