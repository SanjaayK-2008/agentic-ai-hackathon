# Knowledge & Router API Contract

### 1. `POST /context`
Request:
```json
{"task": "Add confirmation modal for refund", "kinds": ["component"], "mode": "hybrid_rerank"}
```
Response:
```json
{"context": "--- MANDATORY REPOSITORY DESIGN CONTRACTS ---\n// Source: ui/Modal.tsx\n...", "files": ["ui/Modal.tsx"], "token_estimate": 140, "latency_ms": 18.5}
```

### 2. `POST /route`
Request:
```json
{"session_id": "sess-101", "task": "Process stripe charge", "node": "developer", "num_files": 2, "has_new_api": true}
```
Response:
```json
{"model": "claude-3-5-sonnet-20241022", "p_hard": 0.88, "reason": "high difficulty score", "node": "developer", "budget_state": {"spent_usd": 1.25, "limit_usd": 10.0, "remaining_usd": 8.75, "state": "ok"}}
```

### 3. `POST /usage`
Request:
```json
{"session_id": "sess-101", "ticket_id": "T-42", "node": "developer", "model": "claude-3-haiku-20240307", "input_tokens": 800, "output_tokens": 250, "latency_ms": 320.0, "retry_count": 0, "p_hard": 0.15}
```
Response:
```json
{"status": "recorded"}
```

### 4. `GET /metrics/cost?session_id=sess-101`
Response:
```json
{"total_usd": 0.5125, "baseline_all_large_usd": 6.15, "saved_usd": 5.6375, "saved_pct": 91.67, "pricing_verified": true, "budget": {"spent_usd": 0.5125, "limit_usd": 10.0, "state": "ok"}, "by_node": [{"node": "developer", "model": "claude-3-haiku-20240307", "calls": 2, "tokens_in": 1600, "tokens_out": 500, "usd": 0.5125, "avg_p_hard": 0.15}]}
```

### 5. `GET /metrics/stream?session_id=sess-101`
Response (SSE stream):
```
: heartbeat

data: {"total_usd": 0.5125, "baseline_all_large_usd": 6.15, "saved_usd": 5.6375, "saved_pct": 91.67, "pricing_verified": true, ...}
```

### 6. `GET /health`
Response:
```json
{"status": "ok"}
```

### 7. `GET /metrics/scorecard?session_id=sess-101`
Response:
```json
{
  "session_id": "sess-101",
  "grade": "A",
  "score": 88.4,
  "cost": {"total_usd": 0.5125, "baseline_all_large_usd": 6.15, "saved_usd": 5.6375, "saved_pct": 91.67, "budget_state": "ok", "remaining_usd": 9.4875},
  "routing": {"decisions": 12, "pass_rate": 0.83, "small_share": 0.75, "escalated": 1, "pass_rate_small": 0.78, "pass_rate_large": 1.0, "hard_share": 0.25, "escalations": 1},
  "guards": {"events": 20, "blocked": 2, "block_rate": 0.1},
  "alerts": []
}
```
`grade` is derived from `score` deterministically: A >= 85, B >= 70, C >= 55, otherwise D.
