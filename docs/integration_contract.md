# Integration Contract

## Node Integration & API Endpoints
- **Developer Node Call**: The LangGraph developer node must call `build_node_inputs(state: SDLCState)`.
- **Usage Tracking**: Developer node records token and execution usage via `POST /usage`.
- **Dashboard Endpoints**: Observability dashboard calls `/metrics/cost` and `/metrics/stream`.

## Field Ownership & Write Permissions
| Field | Owner | Write Permission |
|---|---|---|
| proposal | LLM Nodes | LLM nodes write proposals only |
| compiler_error_trace | Tool Nodes | Tool nodes write error trace |
| status | Tool Nodes | Tool nodes write status |
| current_task | Orchestrator Node | Orchestrator writes task metadata |
| context, files, model, p_hard | Knowledge / Router | Knowledge/Router service returns fields |

## What I Need From You
### LangGraph Developer Teammate
1. Call build_node_inputs(state) to retrieve prompt context and model tier.
2. Provide valid session_id, ticket_id, current_task, retry_count, and error trace.
3. Dispatch token usage and latency metrics to POST /usage after each run.
4. Ensure LLM nodes restrict writes strictly to code proposal fields.
5. Propagate tool-generated compiler errors into compiler_error_trace.

### Dashboard Teammate
1. Call /metrics/cost to display cumulative token and dollar spend.
2. Consume SSE stream from /metrics/stream for live run traces.
3. Surface p_hard classification and selected model for each ticket.
4. Render retrieved contract files and context alongside proposals.
5. Track budget_state transitions and alert on budget exhaustion.
