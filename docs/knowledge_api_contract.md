# Knowledge & Router API Contract

All routes are served by `knowledge/api.py`. JSON in, JSON out unless noted. Validation errors return
HTTP 422 with `{"detail": [...]}`; an unknown pipeline run returns HTTP 404.

### `GET /`
Response: the single-page dashboard HTML (`text/html`), no JSON keys.

### `GET /health`
Response keys: `status`.

### `POST /context`
Request keys: `task` (required, 1-2000 chars), `kinds` (optional list), `mode` (optional, default `hybrid_rerank`).
Response keys: `context`, `files`, `token_estimate`, `latency_ms`.

### `POST /prompt/compile`
Request keys: `state` (SDLC state dict), `node` (default `developer`).
Response keys: `text`, `sections`, `tokens_by_section`, `dropped`, `prefix_hash`.

### `POST /route`
Request keys: `session_id`, `task`, `node`, `num_files`, `has_new_api`.
Response keys: `model`, `p_hard`, `reason`, `node`, `budget_state`.
`budget_state` keys: `spent_usd`, `limit_usd`, `remaining_usd`, `state`.

### `POST /guard/symbols`
Request keys: `code`, `language`, `path`, `session_id`, `node`, `index` (optional in-memory symbol map).
Response keys: `ok`, `unknown` (`symbol`, `line`, `suggestion`), `arity_mismatches` (`symbol`, `line`,
`expected`, `got`), `checked`, `detail`.

### `POST /escalate`
Request keys: `state`, `reason`, `session_id`, `send`.
Response keys: `packet_id`, `saved`, `notified`, `slack_payload`.

### `GET /escalations?session_id=...`
Response keys: `escalations` (list of escalation packets).

### `POST /usage`
Request keys: `session_id`, `ticket_id`, `node`, `model`, `input_tokens`, `output_tokens`, `latency_ms`,
`retry_count`, `p_hard`.
Response keys: `status` (`"recorded"`).

### `GET /metrics/cost?session_id=...`
Response keys: `total_usd`, `baseline_all_large_usd`, `saved_usd`, `saved_pct`, `pricing_verified`,
`budget` (`spent_usd`, `limit_usd`, `state`), `by_node`.

### `GET /metrics/scorecard?session_id=...`
Response keys: `session_id`, `grade`, `score`, `cost`, `routing`, `guards`, `alerts`.
`cost` keys: `total_usd`, `baseline_all_large_usd`, `saved_usd`, `saved_pct`, `budget_state`, `remaining_usd`.
`routing` keys: `decisions`, `pass_rate`, `small_share`, `escalated`, `pass_rate_small`, `pass_rate_large`,
`hard_share`, `escalations`.
`guards` keys: `events`, `blocked`, `block_rate`.
`grade` is deterministic: A >= 85, B >= 70, C >= 55, otherwise D.

### `GET /metrics/stream?session_id=...`
Server-sent events. Each `data:` frame has the same keys as `GET /metrics/cost`.

### `POST /pipeline/run`
Request keys: `ticket` (required, 1-2000 chars), `session_id`, `workspace`, `inject_hallucination`,
`inject_failure`.
Response keys: `session_id`, `ticket`, `status`, `nodes`, `model_calls`, `tokens`, `cost`, `escalation`,
`started_at`, `finished_at` (plus `error` only when status is `error`).
`status` is `done`, `escalated`, `error` or `running`. `nodes` is a list of node results with `node`,
`status`, `model`, `p_hard`, `reason`, `file`, `attempts`, `guard_ok`, `tokens_in`, `tokens_out`,
`cost_usd`, `baseline_usd`, `state_ok`; escalated nodes carry an `escalation` object instead.

### `GET /pipeline/runs?limit=...`
Response keys: `runs` (in-memory run reports, newest first).

### `GET /pipeline/{session_id}`
Response: one run report with the same keys as `POST /pipeline/run`.

### `GET /sessions/{session_id}/replay?limit=...`
Response keys: `session_id`, `events` (`seq`, `type`, `payload`, `ts`), `decisions`, `summary`.
`summary` keys: `event_count`, `event_types`, `decision_count`, `final_states`, `last_event`.
