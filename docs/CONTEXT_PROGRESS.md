# CONTEXT_SPEC progress

## PHASE A — Foundations

- [x] P1 config, tokens, shared types
- [ ] P2 input normalization
- [ ] P3 workspace view
- [ ] P4 symbol extractor

## PHASE B — Layers

- [ ] P5 L1 pinned
- [ ] P6 L5 targets
- [ ] P7 L4 error files
- [ ] P8 L3 imports
- [ ] P9 L2 repo map

## PHASE C — Assembly

- [ ] P10 dedupe and budget
- [ ] P11 serializer and public API
- [ ] P12 fixtures, golden output, determinism

## PHASE D — Integration

- [ ] P13 adapter and kb.read
- [ ] P14 prompt compiler
- [ ] P15 symbol guard
- [ ] P16 escalation, scorecard, API, events
- [ ] P17 DB-optional mode and scripts

## PHASE E — Verification

- [ ] P18 edge-case suite
- [ ] P19 performance and context evaluation
- [ ] P20 final audit, manifests, docs

## Notes

- MISSING: `KB_READ_TOKEN_CAP` has no default in the supplied section 3. Its budget-invariant test is skipped rather than assigning an undocumented value.
- MISMATCH: P1 requests an empty `knowledge/context/__init__.py`; its existing public exports are retained to avoid breaking current callers.
- MISMATCH: existing `CONTEXT_TOKEN_CAP=1200` is retained; the spec narrative mentions 1500 but does not list a replacement default.
- LIMITED: only P1 is executed. Workspace snapshots, five context layers, import resolution, PageRank, budget cascading, golden tests, and benchmarks remain P2–P20 work.
- LIMITED: optional packages are not installed automatically. Heuristic tokens are the default; tiktoken is opt-in and falls back safely. The existing built-in symbol extractor is unchanged.
