# GRAND_SPEC (working copy)

This file is the repository's working copy of the external phase spec. It was reconstructed from
`docs/blueprint_mapping.md`, `docs/BUILD_PROGRESS.md` and the code that exists in this repo, because the
external original was never committed. Keep it in sync with the code; it is not an authority beyond this repo.

## RULES

1. LLMs propose, deterministic code decides. New code makes no LLM calls and no network calls, except
   `escalation.notify` which is disabled unless `send=True` and `SLACK_WEBHOOK_URL` is set.
2. Python 3.11 target (3.12 is used locally). Type hints on public functions; `logging`, never `print`.
3. Settings live only in `knowledge/config.py`; shared types live only in `knowledge/contracts.py`.
4. Parameterized SQL only. No string-formatted queries.
5. `knowledge.kb` exposes exactly `read` and `write`. Writes are gated by `KB_WRITE_POLICY`; versions and a
   hash-chained audit trail are mandatory.
6. Guard, metering, event and escalation helpers never raise: they catch at the boundary and return a safe
   default (`None`, `[]`, zeroed summary, or `ok=True` for the guard).
7. Secrets (`BEGIN PRIVATE KEY`, `api_key=`, `password=`, bearer tokens) are redacted before anything is
   traced, stored or escalated.
8. Tests run offline with the embedder, CrossEncoder, clock, LLM and database mocked.
9. Work is tracked in `docs/BUILD_PROGRESS.md`; an item is only ticked when its named files exist and its
   tests pass.
10. Public signatures already imported by another module are frozen.

## ITEMS

| ID | Item | Required code | Acceptance |
|----|------|---------------|------------|
| I0 | Contract-first state | `knowledge/state.py`, `knowledge/contracts.py`, `contracts/sdlc_state_fields.json` | `validate_state` normalizes camel/snake keys; invalid state returns errors instead of raising |
| I1 | Append-only session log | `knowledge/events.py`, `session_events` | `log_event` never raises; payload is redacted JSON |
| I2 | Deterministic prompt compiler | `knowledge/prompt_compiler.py`, `knowledge/prompts/system_rules.txt` | Fixed section order, `len(text)//4` tokens, identical input gives identical `prefix_hash` |
| I3 | Failure memory | `knowledge/lessons.py`, `knowledge/trace.py` | `error_signature` is stable; `lookup_lessons` returns [] offline |
| I4 | Governed knowledge store | `knowledge/kb/store.py`, `knowledge/kb/audit.py`, migration 005 | Exactly `read`/`write` exported; actor allow-list; versioning and audit hash chain |
| I5 | Symbol guard | `knowledge/guards/symbols.py`, `kb_symbols` | Unknown imports/arity rejected with suggestions; DB failure returns `ok=True` |
| I6 | Escalation packets | `knowledge/escalation.py`, `dlq_packets` | Packet under 16 KB, redacted, Slack Block Kit payload, optional notify |
| I7 | Guarded routing | `knowledge/router/guarded_route.py`, `knowledge/metering/budget.py` | ok/warn/exceeded states; retry escalation; critical nodes never downgraded on warn |
| I8 | Outcome learning | `knowledge/router/outcomes.py`, `knowledge/router/retrain.py`, `route_outcomes` | Deterministic labels; retrain gated by `RETRAIN_MIN_ROWS`, dry-run by default |
| I9 | Scorecard | `knowledge/metering/scorecard.py`, `knowledge/metering/tracker.py` | Grade A-D from savings, pass rate and block rate; safe zeroed card offline |
| I10 | Replay | `knowledge/replay.py` | Rebuilds timeline from `session_events` + outcomes; empty timeline offline |
| X1 | Bootstrap and docs | `scripts/bootstrap.ps1`, `scripts/doctor.py`, `scripts/final_check.py`, `scripts/smoke.py`, `knowledge/demo/run_demo.py` | Every documented command runs; failures state the fixing command |

## PHASE ORDER

Phases 1-5 in `docs/BUILD_PROGRESS.md` are the delivery order (foundation, prompt/memory, guards/escalation,
learning/metrics, integration). Phase 6 covers the runnable orchestrator, API, dashboard and packaging.
Execute only named phases and tick them only after the named files exist.
