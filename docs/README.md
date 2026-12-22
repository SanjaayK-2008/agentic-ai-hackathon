# Guardrailed Agentic SDLC

**LLMs propose, deterministic code decides.** This project is the knowledge, guardrail, routing and metering layer for an agentic software-delivery pipeline. Every new code path is deterministic Python: no external LLM calls are made. LLM output is simulated inside the orchestrator so the whole system is runnable offline.

## What runs today

- A six-node SDLC pipeline: `pm -> architect -> developer -> qa -> security -> devops`
- Difficulty routing (small vs. large model) with budget, runaway and retry-aware escalation
- Deterministic prompt compilation, error-signature lessons, repository context assembly
- Symbol guard (TypeScript/TSX/Python/OpenAPI imports and arity), escalation packets to a Slack-ready payload and DLQ
- Usage metering, savings vs. an all-large baseline, per-session scorecards, event replay
- Outcome learning: labels, dataset export and a gated router retrain
- Governed knowledge store (`read` / `write` only, actor allow-list, versioning, hash-chained audit)
- FastAPI service plus a single-page dashboard (served at `/`, no build step)

PostgreSQL + pgvector is optional. When the database is unreachable, connections fail fast (2s timeout + 10s circuit breaker) and every DB-backed helper returns safe defaults, so tests, the demo, the pipeline and the dashboard still work.

## Quick start (offline)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r knowledge/requirements.txt
```

Run the dashboard and API:

```powershell
python -m knowledge.api
# open http://127.0.0.1:8000
```

Run one ticket through the pipeline:

```powershell
python scripts/run_pipeline.py "Add a greeting banner to the settings page" --workspace .demo_ws
```

Expected: status `done`, `pm` and `architect` always on the large model, the other nodes routed by difficulty (`security` escalates to large when its difficulty score exceeds 0.3), and non-zero savings.

Exercise the guardrails:

```powershell
# hallucinated imports are rejected, then recovered on retry with the large model
python scripts/run_pipeline.py "Add a greeting banner" --hallucination --workspace .demo_ws

# permanent developer failure escalates after 3 attempts (exit code 2)
python scripts/run_pipeline.py "Add a greeting banner" --failure
```

## Quick start (with Postgres)

```powershell
docker compose -f knowledge/docker-compose.yml up -d pgvector
python scripts/init_db.py
python -m knowledge.ingest --path knowledge/corpus --reset --index
python -m knowledge.router.train           # learned router -> router/model.joblib + metrics.json
python -m knowledge.api
```

The first ingest downloads the local embedding model (`BAAI/bge-small-en-v1.5`). Copy `.env.example` to
`.env` (or set the variables in your shell). All settings flow through `knowledge/config.py`.
If Postgres is not running, `scripts/smoke.py` skips the DB steps and still runs `final_check.py` and pytest.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Dashboard UI |
| GET | `/health` | Liveness |
| POST | `/context` | Assemble repository context for a task |
| POST | `/prompt/compile` | Compile a deterministic node prompt from state |
| POST | `/route` | Guarded routing decision + budget state |
| POST | `/guard/symbols` | Symbol guard over proposed code (optional in-memory `index`) |
| POST | `/escalate` | Build/save an escalation packet, optionally notify Slack |
| GET | `/escalations?session_id=` | List escalation packets for a session |
| POST | `/usage` | Record a usage row |
| GET | `/metrics/cost?session_id=` | Cost, baseline and savings |
| GET | `/metrics/scorecard?session_id=` | Grade, routing, guard and alert summary |
| GET | `/metrics/stream?session_id=` | Server-sent metrics stream |
| POST | `/pipeline/run` | Run the full deterministic pipeline |
| GET | `/pipeline/runs` | In-memory run registry |
| GET | `/pipeline/{session_id}` | Single run report |
| GET | `/sessions/{session_id}/replay` | Replay events and outcome decisions |

Interactive docs: `http://127.0.0.1:8000/docs`.

## Verification

```powershell
.venv\Scripts\python -m pytest            # offline suite
.venv\Scripts\python scripts\smoke.py     # DB if reachable, otherwise offline checks + pytest
.venv\Scripts\python scripts\final_check.py
.venv\Scripts\python scripts\doctor.py --offline
.venv\Scripts\python scripts\repair_audit.py --sync
.venv\Scripts\python knowledge\demo\run_demo.py --scenario all
.venv\Scripts\python -m knowledge.kb audit
.venv\Scripts\python -m knowledge.eval.eval_retrieval
.venv\Scripts\python -m knowledge.router.evaluate
.venv\Scripts\python scripts\make_figures.py
```

`scripts/smoke.py` initializes the DB, ingests the corpus and runs the test suite when Postgres is up; it
skips those two steps with a clear message when the DB is unreachable. `scripts/bootstrap.ps1` sets up the venv
and runs the offline checks.

## Layout

```
knowledge/
  adapter.py          node inputs: state -> context, routing, prompt, lessons
  context/            deterministic <codebase_context> assembly; no DB/kb/events/LLM imports
  orchestrator.py     deterministic six-node pipeline
  api.py, dashboard.py
  prompt_compiler.py  fixed-section prompts, token estimates, prefix hash
  retrieve.py, rerank.py, chunker.py, ingest.py, import_repo.py
  guards/symbols.py   symbol/import/arity guard
  router/             difficulty router, guarded route, outcomes, retrain
  metering/           pricing, budget, tracker, scorecard
  escalation.py, events.py, replay.py, lessons.py, state.py, kb/
scripts/              pipeline CLI, DB init, smoke, repair audit, doctor, final checks, demo
tests/                offline tests with mocked DB/embeddings/LLM
docs/                 API contract, blueprint mapping, innovation notes
```

## Design invariants

- `knowledge/contracts.py` is the only shared type module; changes are deliberate.
- `knowledge/config.py` is the only settings module; no scattered `os.getenv`.
- Code context is assembled deterministically from disk; `knowledge/context/**` imports no DB, kb, events,
  HTTP or LLM module, so the pipeline works with Postgres down.
- Parameterized SQL only; logging via `logging`, never `print`.
- Guard/metering/logging helpers never raise; they degrade to safe defaults.
- Secrets are redacted before anything is traced or escalated.

## Known limitations

- Local Python is 3.12; the spec targets 3.11. Both work, but CI should pin 3.11.
- `sentence-transformers` is installed by `knowledge/requirements.txt`; the first embedding download needs
  network access. Without it, routing uses a deterministic keyword heuristic and retrieval returns empty
  context instead of failing the node.
- Postgres/pgvector is optional. Start it with Docker for ingestion, events, outcomes and audit records.
