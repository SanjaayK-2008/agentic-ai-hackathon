# Slide Innovations

Ten-slide outline for the hackathon pitch. Keep one claim per slide; the demo runs offline.

## Slide 1 - Claim
- "LLMs propose. Deterministic code decides."
- The knowledge layer adds zero LLM calls and zero network calls by default.
- Measurable: cost saved vs all-large baseline, guard blocks, escalations with context.

## Slide 2 - The failure loop
- Agent retries the same broken edit, burns tokens, invents imports, then goes silent.
- Existing stack logs tokens but not decisions; nobody can replay the run.

## Slide 3 - Innovation I0-I1: contract + ledger
- Typed `SDLCState`, camelCase tolerated, lenient `NodeView` for degraded input.
- Append-only `session_events` with per-session seq; replay rebuilds the run.

## Slide 4 - Innovation I2: deterministic prompts
- Fixed section order: system, task, contracts, status, fixes, error.
- Token estimate `len//4`, budget trimming order, stable `prefix_hash` for cache hits.
- Demo: compile twice, identical hash.

## Slide 5 - Innovation I3-I4: memory you can trust
- Error signatures normalize paths/line numbers/literals, so "same error" is hashable.
- kb exposes exactly `read` and `write`; actors are allow-listed; writes are versioned and hash-chained; secrets redacted.

## Slide 6 - Innovation I5: symbol guard
- Local symbol index for TS/TSX, Python and OpenAPI.
- Flags invented internal imports with a difflib suggestion and arity mismatches.
- Blocked before the file is written, not after CI.

## Slide 7 - Innovation I7 + I6: stop safely
- Budget: ok / warn (80%) / exceeded (100%); security and architect never downgraded.
- Retry 1 stays cheap, retry 2 forces large, retry 3 escalates to a human.
- Packet: pruned trace, signature, cost, sources, lessons, three next steps; Slack optional.

## Slide 8 - Innovation I8-I9: learn and prove
- Outcomes labelled deterministically; retrain gated on volume and class balance.
- Scorecard: saved USD/pct vs baseline, small-model share, pass rate by tier, guard block rate, grade.

## Slide 9 - Innovation I10 + X1: replay and bootstrap
- One command: `scripts/bootstrap.ps1`, then `scripts/run_demo.ps1` (offline demo).
- `scripts/final_check.py` asserts every innovation with mocks; `doctor.py` diagnoses the env.

## Slide 10 - Results and next
- All acceptance tests offline; DB optional for demo.
- Live numbers: `GET /metrics/cost`, `GET /metrics/scorecard`, SSE `/metrics/stream`.
- Next: wire outcomes from the LangGraph node, tune threshold on real tickets.
