# Build progress

## PHASE 1 Foundation
- [x] 1.1 knowledge/migrations/004_innovations.sql (kb_symbols, guard_events, dlq_packets, route_outcomes, session_events)
- [x] 1.2 knowledge/events.py (log_event) + tests/test_events.py
- [x] 1.3 knowledge/kb/kinds.py lesson kind (KINDS, KB_WRITE_POLICY, can_write) + knowledge/config.py settings (done)
- [x] 1.4 knowledge/state.py (SDLCState models, normalize_keys, validate_state) + scripts/export_state_schema.py + tests/test_state_conformance.py
- [x] 1.5 knowledge/trace.py (prune_trace) + tests/test_trace.py
- [ ] USER CHECK 1: python scripts/smoke.py ; python scripts/export_state_schema.py

## PHASE 2 Prompt and memory
- [x] 2.1 knowledge/prompts/system_rules.txt
- [x] 2.2 knowledge/prompt_compiler.py (compile_prompt) + tests/test_prompt_compiler.py
- [x] 2.3 knowledge/lessons.py (error_signature, record_lesson, lookup_lessons) + tests/test_lessons.py
- [x] 2.4 knowledge/adapter.py + knowledge/api.py wiring (POST /prompt/compile)
- [ ] USER CHECK 2: python scripts/smoke.py

## PHASE 3 Guards and escalation
- [x] 3.1 knowledge/guards/symbols.py (index_symbols, check_symbols) + tests/test_symbol_guard.py
- [x] 3.2 knowledge/ingest.py --index flag + API POST /guard/symbols
- [x] 3.3 knowledge/escalation.py (build_packet, save_packet, to_slack_payload, notify) + tests/test_escalation.py
- [x] 3.4 knowledge/router/guarded_route.py escalation reasons + API /escalate, GET /escalations
- [ ] USER CHECK 3: python scripts/smoke.py

## PHASE 4 Learning and metrics
- [x] 4.1 knowledge/router/outcomes.py + knowledge/router/router.py model_hash
- [x] 4.2 knowledge/router/retrain.py + tests/test_outcomes.py
- [x] 4.3 knowledge/metering/scorecard.py + API /metrics/scorecard + docs/knowledge_api_contract.md + tests/test_scorecard.py
- [x] 4.4 knowledge/adapter.py + knowledge/kb/__init__.py event logging + knowledge/replay.py + tests/test_replay.py
- [ ] USER CHECK 4: python scripts/smoke.py

## PHASE 5 Integration, bootstrap, docs
- [x] 5.1 tests/test_innovations_e2e.py
- [x] 5.2 scripts/final_check.py + scripts/doctor.py + knowledge/demo/run_demo.py scenarios
- [x] 5.3 scripts/bootstrap.ps1 + scripts/run_demo.ps1
- [x] 5.4 docs/blueprint_mapping.md + docs/problems_innovations.md + docs/slide_innovations.md
- [ ] USER CHECK 5: python scripts/smoke.py ; python scripts/final_check.py ; powershell -ExecutionPolicy Bypass -File scripts/bootstrap.ps1

## PHASE 6 Full runnable project
- [x] 6.1 knowledge/orchestrator.py deterministic pm -> architect -> developer -> qa -> security -> devops pipeline with guard retries, escalation, usage/outcome recording and run registry
- [x] 6.2 knowledge/api.py pipeline + replay endpoints and knowledge/dashboard.py single-page UI at GET /
- [x] 6.3 offline routing fix: retrieval failure degrades context only; easy tickets route developer/qa/devops to the small model (~42% savings)
- [x] 6.4 tests/test_pipeline_api.py (happy path, hallucination recovery, escalation, registry, API smoke)
- [x] 6.5 knowledge/cli.py + scripts/run_pipeline.py + scripts/init_db.py
- [x] 6.6 README.md + pyproject.toml + .env.example + updated knowledge/requirements.txt
- [x] 6.7 scripts/smoke.py ingest fixed to use --path ; bootstrap tolerates an unreachable database
- [ ] USER CHECK 6: python scripts/run_pipeline.py "Add a greeting banner" --workspace .demo_ws

## PHASE 7 Runtime repair and full verification
- [x] 7.1 knowledge/kb/kinds.py registry (KINDS, LESSON_KIND, KB_WRITE_POLICY, can_write)
- [x] 7.2 knowledge/kb/reader.py uses knowledge.db.get_conn (removed psycopg2/get_connection bug)
- [x] 7.3 knowledge/metering/__init__.py and knowledge/demo/__init__.py so every package imports cleanly
- [x] 7.4 scripts/repair_audit.py --sync + generated docs/REPAIR_REPORT.md + docs/GRAND_SPEC.md working copy
- [x] 7.5 scripts/smoke.py runs final_check + pytest when Postgres is offline and the full DB path when it is up
- [x] 7.6 adapter returns status_summary + degraded; docs and contracts list all 11 return keys
- [x] 7.7 git repository initialized; dependencies installed; pgvector running via Docker Compose
- [x] 7.8 knowledge/router/router.py tolerates list/array-like model outputs and 1-D embeddings; test_router passes with sentence-transformers installed
- [x] 7.9 knowledge/orchestrator.py emits contract-valid state (original_prompt, current_task.id, workspace_dir) so every node reports state_ok=true
- [x] 7.10 scripts/make_figures.py accepts both list and summary-dict forms of knowledge/router/eval.json; figures regenerate cleanly
- [ ] USER CHECK 7: docker compose -f knowledge/docker-compose.yml up -d pgvector ; python scripts/smoke.py

## PHASE 8 Deterministic context layer (reconciliation)
- [x] 8.1 `knowledge/context/normalize.py` accepts camel/snake, flat/nested error_context, current_modifications and string tasks
- [x] 8.2 `knowledge/context/tokens.py` count_tokens is chars/3.8 with a 28000 ceiling and per-section caps
- [x] 8.3 `knowledge/context/extract.py` shared symbol extractor used by the guard and the assembler
- [x] 8.4 `knowledge/context/assembler.py` fetch_architectural_context emits `<codebase_context>` XML plus a PROJECT KNOWLEDGE block
- [x] 8.5 `knowledge/context/__init__.py` exports the public surface; `tests/test_context.py` enforces the import boundary
- [x] 8.6 `knowledge/kb/__init__.py` read gains optional state= and task=; `__all__` stays ["read", "write"]
- [x] 8.7 `knowledge/guards/symbols.py` checks the live workspace first and falls back to kb_symbols
- [x] 8.8 `knowledge/adapter.py` merges code context with optional project knowledge via `knowledge/config.py` CONTEXT_USE_KB
- [x] 8.9 `.env.example` documents CONTEXT_USE_KB; docs/integration_contract.md and README describe the layer

## Notes
- 1.3: resolved in phase 7.1. `knowledge/kb/kinds.py` now defines the nine documented kinds and the write
  policy; `lessons.py` continues to read/write `kind="lesson"`.
- 1.1: init_db now also applies knowledge/migrations/*.sql and knowledge/kb/migrations/*.sql in name order, so 004 (and previously unused 003) actually run.
- pydantic>=2 added to knowledge/requirements.txt for knowledge/state.py.
- kb layer was empty (kb/__init__.py, no kb_items table). Decision: minimal store built in knowledge/kb/store.py + migration 005_kb_items.sql; kb exposes exactly read and write; KBItem gained version.
- 2.4: adapter.py has no record_node_result (only build_node_inputs); success-path record_lesson wiring is pending that function.
- 3.2: ingest --index runs index_symbols on ingested files (or the --path root) after ingest; it is best-effort and logs failures.
- 3.3: notify requires both send=True and config.SLACK_WEBHOOK_URL; slack_payload is returned by /escalate even when nothing is sent.
- 4.1: DifficultyRouter.model_hash() returns a 12-char sha256 of model.joblib, or "heuristic" when no bundle is loaded; record_outcome stores it.
- 4.2: retrain() defaults to dry_run (writes router/retrain_dataset.csv only); real training requires dry_run=False and enough labelled rows (config.RETRAIN_MIN_ROWS).
- 4.4: kb.read/kb.write (wrappers in knowledge/kb/__init__.py) emit kb_read/kb_write events with session_id="kb" by default; signatures gained optional session_id/conn, existing calls unchanged.
- 5.x: final_check.py and the e2e tests run fully offline (DB/network mocked). doctor.py only warns when the DB is unreachable; use --strict to fail on errors.
- 5.x: knowledge/demo/ is a namespace package (no __init__.py needed); run it with scripts/run_demo.ps1 or python knowledge/demo/run_demo.py.
- PRE-EXISTING: scripts/smoke.py called `python -m knowledge.ingest knowledge/corpus` (positional) while ingest requires `--path`; fixed in phase 6.7.
- 6.1: the orchestrator simulates deliverables deterministically (no LLM calls). `--hallucination` injects unknown imports into developer/qa; `--failure` forces developer failure. Guard rejections retry on the large model, then escalate with `retries_exhausted`.
- 6.3: `knowledge/adapter.py` wraps `assemble_context` and `lookup_lessons` separately. A retrieval failure no longer discards the routing decision or compiled prompt.
- 6.4: API guard endpoint accepts an optional in-memory `index` so the symbol guard is testable without Postgres.
- 6.6: pyproject exposes `guardrailed-pipeline` and `guardrailed-api` console scripts; `pip install -e .[dev]` is supported.
- 7.8: `predict_proba`/`predict` output is normalized with `np.asarray` and embeddings are raveled, so mocked lists and real numpy arrays both work; the learned router trains via `python -m knowledge.router.train`.
- 7.9: the pipeline state now includes `original_prompt`, `current_task.id` and `workspace_dir`; previously every node reported `state_ok=false` because `validate_state` requires those fields.
- 7.10: `evaluate.py` writes `all_rows` as a single summary dict; `make_figures.py` wraps it into a row for plotting, and the invalid `\$` f-string escapes are removed.
- 8.x: context token hierarchy is files 6000, modifications 1800, symbols 1500, errors 1500, project knowledge 1800; the sum (12600) stays under the 28000 ceiling. Truncation drops whole files/symbols first and is deterministic.
- 8.x: `fetch_architectural_context` returns empty when no workspace file is readable, so the adapter keeps the legacy knowledge block alone. Old contract markers therefore survive only in `retrieve.assemble_context`.
- 8.x: guard live-workspace scanning is bounded to 200 files and skips `.git`, `.venv`, `node_modules`, caches and build output.
