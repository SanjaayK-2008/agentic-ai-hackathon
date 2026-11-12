# HANDOFF

## Status
All five knowledge-layer phases are implemented, tested offline, and packaged as a runnable project. No external LLM calls exist in any code path; the orchestrator simulates proposals deterministically.

## Run it
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r knowledge/requirements.txt
python -m knowledge.api                 # dashboard + API at http://127.0.0.1:8000
python scripts/run_pipeline.py "Add a greeting banner to the settings page" --workspace .demo_ws
```

Postgres is optional. `knowledge/db.py` uses a 2s connect timeout plus a 10s offline circuit breaker, and DB-backed helpers return safe defaults.

## Verified
- `python -m pytest` -> 136 passed (see BUILD_PROGRESS.md)
- `python scripts/final_check.py` -> offline acceptance checks pass
- `python scripts/doctor.py --offline`
- `python knowledge/demo/run_demo.py --scenario all`
- Pipeline smoke: easy ticket routes developer/qa/devops small with ~42% savings; hallucination recovers on retry with the large model; forced failure escalates with `retries_exhausted`.

## Architecture
- `knowledge/adapter.py` builds node inputs; retrieval failure only empties context and never discards routing.
- `knowledge/orchestrator.py` runs pm -> architect -> developer -> qa -> security -> devops with guard retries and escalation.
- `knowledge/api.py` + `knowledge/dashboard.py` expose the pipeline, metrics, replay and escalation endpoints.
- Guard/metering/event helpers never raise; failures degrade to safe defaults.

## Known limitations
- Spec targets Python 3.11; local development used 3.12.
- `sentence-transformers` is not installed locally, so routing uses a deterministic keyword heuristic and retrieval returns empty context. Install requirements for the ML path.
- Phase 1.3 (dedicated `lesson` KB kind) remains unimplemented.
- In-memory run registry (`knowledge/orchestrator._SESSIONS`) is process-local; durable history lives in `session_events` / `route_outcomes` when Postgres is available.

## Frozen
`knowledge/contracts.py`, `knowledge/config.py`, `knowledge/db.py` are treated as frozen; `db.py` was changed once to add fail-fast timeouts and an offline circuit breaker.
