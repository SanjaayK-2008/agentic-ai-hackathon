# Problems and Innovations

Each row states the failure mode in agentic SDLC loops, the deterministic mechanism that addresses it, and the check that proves it.

| Problem | Innovation | Mechanism | Evidence |
|---------|------------|-----------|----------|
| Nodes drift from the agreed state shape; camelCase payloads break downstream code | Typed contract (I0) | Pydantic `SDLCState` with camelCase normalization, lenient `NodeView` for degraded input | `tests/test_state_conformance.py` |
| Nobody can explain what the agent saw or decided | Session log + replay (I1, I10) | Append-only `session_events` with per-session seq and redaction; `replay_session` rebuilds the timeline | `tests/test_events.py`, `tests/test_replay.py` |
| Prompt size varies, secrets and stack noise leak into prompts, cost is unpredictable | Deterministic compiler (I2) | Fixed section order, token estimate, mandatory sections, trim order, `prefix_hash` | `tests/test_prompt_compiler.py` |
| Same error repeats across retries | Failure memory (I3) | Error signatures normalize paths/line numbers/literals; lessons stored in kb with `times_seen` | `tests/test_lessons.py` |
| Knowledge store accepts writes from anyone and silently mutates content | Governed kb (I4) | Exactly two public functions; actor allow-list (`tool`, `orchestrator`, `human`), versioning, hash-chained audit, secret redaction | `tests/test_lessons.py` (actor rejection) |
| LLM invents imports and wrong call signatures | Symbol guard (I5) | Local symbol index (TS/TSX/Py/OpenAPI), internal-import checking, arity heuristic, difflib suggestions | `tests/test_symbol_guard.py` |
| Retry loops burn budget instead of stopping | Guarded routing (I7) | Budget states ok/warn/exceeded, retry-aware escalation, critical nodes never downgraded | `tests/test_budget.py` |
| A stuck ticket disappears without context for humans | Escalation packets (I6) | Bounded (<16KB) redacted packet with cost, sources, lessons, next steps; DLQ row; optional Slack | `tests/test_escalation.py` |
| Routing quality never improves from experience | Outcome learning (I8) | Outcomes labelled deterministically (hard unless the small model passed); retrain gate requires row count + both classes | `tests/test_outcomes.py` |
| Savings claims are unauditable | Scorecard (I9) | Baseline-all-large comparison, budget state, pass rates, guard block rate, deterministic grade | `tests/test_scorecard.py` |
| Demo depends on a live DB and model downloads | Bootstrap X1 | `bootstrap.ps1`, `doctor.py`, `final_check.py`, offline `run_demo.py` with mocked dependencies | `scripts/final_check.py` |

## Guarantees

- **No LLM calls in the knowledge layer.** Proposals come from LLM nodes; every decision here is code.
- **No network by default.** The only outbound call is `notify()` and it needs both `SLACK_WEBHOOK_URL` and `send=True`.
- **Never raise at boundaries.** Guards, metering, logging, kb and replay return safe defaults on failure.
- **Secrets never persist.** `BEGIN PRIVATE KEY` blocks, `api_key=`/`password=` assignments and bearer tokens are redacted before storage or return.
- **Parameterized SQL only.** All queries use `%s` placeholders; no string interpolation of values.
- **Settings live in `knowledge/config.py`** (`SESSION_BUDGET_USD`, `PROMPT_BUDGET_TOKENS`, `LESSON_TOP_K`, `RETRAIN_MIN_ROWS`, `EVENTS_ENABLED`, `SLACK_WEBHOOK_URL`).

## Cost model

`baseline_all_large_usd` prices every recorded call at the large-model rate; `saved_usd` is the difference to actual spend. The router's job is to protect `pass_rate_small` while growing `small_share`; the scorecard exposes both so savings cannot be claimed by degrading quality silently.
