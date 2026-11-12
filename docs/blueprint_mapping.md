# Blueprint Mapping

How the knowledge-layer blueprint maps onto the repository. LLMs propose; deterministic code decides. No new module calls an LLM.

| ID | Innovation | Code | Surface |
|----|------------|------|---------|
| I0 | Contract-first state | `knowledge/state.py`, `knowledge/contracts.py`, `contracts/sdlc_state.schema.json` | `validate_state`, `NodeView` |
| I1 | Append-only session log | `knowledge/events.py`, `session_events` | `log_event` |
| I2 | Deterministic prompt compiler | `knowledge/prompt_compiler.py`, `knowledge/prompts/system_rules.txt` | `compile_prompt`, `POST /prompt/compile` |
| I3 | Failure memory | `knowledge/lessons.py`, `knowledge/trace.py` | `error_signature`, `record_lesson`, `lookup_lessons` |
| I4 | Governed knowledge store | `knowledge/kb/store.py`, `knowledge/kb/audit.py`, `kb_items` | `kb.read`, `kb.write` (exactly two public functions) |
| I5 | Symbol guard | `knowledge/guards/symbols.py`, `kb_symbols` | `index_symbols`, `check_symbols`, `POST /guard/symbols` |
| I6 | Escalation packets | `knowledge/escalation.py`, `dlq_packets` | `build_packet`, `save_packet`, `notify`, `POST /escalate`, `GET /escalations` |
| I7 | Cost-aware guarded routing | `knowledge/router/guarded_route.py`, `knowledge/metering/budget.py` | `guarded_route`, `POST /route` |
| I8 | Outcome learning | `knowledge/router/outcomes.py`, `knowledge/router/retrain.py`, `route_outcomes` | `record_outcome`, `fetch_outcomes`, `retrain` |
| I9 | Scorecard | `knowledge/metering/scorecard.py`, `knowledge/metering/tracker.py` | `build_scorecard`, `GET /metrics/scorecard` |
| I10 | Replay | `knowledge/replay.py` | `replay_session` |
| X1 | Bootstrap | `scripts/bootstrap.ps1`, `scripts/doctor.py`, `scripts/final_check.py`, `knowledge/demo/run_demo.py` | CLI |

## Determinism rules

1. New code contains no LLM calls and no network calls except `escalation.notify` (disabled by default, requires `SLACK_WEBHOOK_URL` and `send=True`).
2. Router decisions come from a local scikit-learn model or the heuristic fallback in `knowledge/router/router.py`.
3. Prompt assembly is byte-stable: fixed section order, `len(text)//4` token estimate, sha256 `prefix_hash`.
4. Retraining is gated by `RETRAIN_MIN_ROWS` and label balance; `retrain()` defaults to dry-run.
5. Budget decisions: `warn` at 80% of `SESSION_BUDGET_USD`, `exceeded` at 100%; critical nodes are never downgraded on warn.

## Data flow

```
SDLCState --> validate_state --> NodeView --> compile_prompt --> node input
                                    |                |
                                    |                +--> lessons (error signature)
                                    +--> guarded_route --> model tier
                                    +--> check_symbols --> GuardReport
                                    +--> build_packet --> dlq_packets --> notify
outcome rows --> outcome_stats --> scorecard
session_events + route_outcomes --> replay_session
```

## Migration order

`knowledge/db.py::init_db` applies `schema.sql`, then every `knowledge/migrations/*.sql` and `knowledge/kb/migrations/*.sql` in name order, so 004 (innovations) and 005 (kb_items) are always applied.
