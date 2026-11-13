# Integration Contract

## Node Integration & API Endpoints
- **Developer Node Call**: The LangGraph developer node must call `build_node_inputs(state: SDLCState, node: str)`.
- **Usage Tracking**: Developer node records token and execution usage via `POST /usage`.
- **Dashboard Endpoints**: Observability dashboard calls `/metrics/cost`, `/metrics/scorecard` and `/metrics/stream`.
- **Pipeline Surface**: The deterministic orchestrator is reachable through `POST /pipeline/run` and inspected
  with `GET /pipeline/runs`, `GET /pipeline/{session_id}` and `GET /sessions/{session_id}/replay`.

## `build_node_inputs` return keys
| Key | Type | Meaning |
|---|---|---|
| `context` | `str` | Deterministic `<codebase_context>` XML from the live workspace, followed by a `--- PROJECT KNOWLEDGE ---` block when `CONTEXT_USE_KB` is on; empty when there is nothing concrete to assemble |
| `files` | `list[str]` | Source files used for the context (knowledge files first, then code files) |
| `model` | `Optional[str]` | Routed model id; `None` means escalate to a human |
| `p_hard` | `float` | Difficulty probability in `[0, 1]` |
| `budget_state` | `dict` | `spent_usd`, `limit_usd`, `remaining_usd`, `state` (`ok`/`warn`/`exceeded`) |
| `status_summary` | `dict` | `state` (`ok`/`degraded`/`invalid`/`unavailable`), `errors`, `retry_count`, `context_chars`, `files` |
| `degraded` | `bool` | True when context, lessons, or state validation degraded |
| `state_ok` | `bool` | Result of state validation |
| `state_errors` | `list[str]` | Validation error messages |
| `prompt` | `str` | Compiled deterministic prompt |
| `tokens_by_section` | `dict[str, int]` | Estimated tokens per prompt section |

The adapter also returns `lessons` and `escalation_hint` for the orchestrator; they are implementation
detail and are not part of this shared contract. `build_node_inputs` never raises: boundary failures return
safe defaults with `model` set to the large model, `degraded=True`, and empty context/prompt.

## Deterministic context layer
- `knowledge.context.fetch_architectural_context(state, task)` assembles code context from disk only. The
  package imports no database, knowledge-base, event, HTTP or LLM module (enforced by `tests/test_context.py`).
- One normalizer accepts camelCase and snake_case, flat and nested `error_context`, `current_modifications`
  and `current_file_modifications`, and a string or object task.
- `knowledge.context.tokens.count_tokens` is the single estimator (`chars / 3.8`, ceiling 28000).
- `knowledge.guards.symbols.check_symbols(..., workspace=...)` reads the live workspace first and falls back
  to `kb_symbols`; both use the shared extractor in `knowledge.context.extract`.
- `knowledge.kb.read(state=..., task=...)` derives a query when none is supplied; `kb.__all__` is unchanged.

## Field Ownership & Write Permissions
| Field | Owner | Write Permission |
|---|---|---|
| proposal | LLM Nodes | LLM nodes write proposals only |
| compiler_error_trace | Tool Nodes | Tool nodes write error trace |
| status | Tool Nodes | Tool nodes write status |
| current_task | Orchestrator Node | Orchestrator writes task metadata |
| context, files, model, p_hard, budget_state, status_summary, degraded, state_ok, state_errors, prompt, tokens_by_section | Knowledge / Router | Knowledge/Router service returns fields |

## What I Need From You
### LangGraph Developer Teammate
1. Call `build_node_inputs(state, node)` to retrieve prompt context, model tier and `status_summary`.
2. Provide valid session_id, ticket_id, current_task, retry_count, and error trace.
3. Dispatch token usage and latency metrics to `POST /usage` after each run.
4. Ensure LLM nodes restrict writes strictly to code proposal fields.
5. Propagate tool-generated compiler errors into compiler_error_trace.

### Dashboard Teammate
1. Call `/metrics/cost` to display cumulative token and dollar spend.
2. Consume the SSE stream from `/metrics/stream` for live run traces.
3. Surface p_hard classification and selected model for each ticket.
4. Render retrieved contract files and context alongside proposals.
5. Track `budget_state` transitions and show `degraded`/`status_summary` when the knowledge layer degrades.
