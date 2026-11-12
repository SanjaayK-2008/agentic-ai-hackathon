import asyncio
import json
import logging
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from knowledge.contracts import UsageRecord
from knowledge.dashboard import DASHBOARD_HTML
from knowledge.escalation import build_packet, list_packets, notify, save_packet, to_slack_payload
from knowledge.guards.symbols import GuardReport, check_symbols
from knowledge.lessons import lookup_lessons
from knowledge.metering.budget import check_budget
from knowledge.metering.scorecard import build_scorecard
from knowledge.metering.tracker import record_usage, usage_summary
from knowledge.orchestrator import get_run, list_runs, run_pipeline
from knowledge.prompt_compiler import CompiledPrompt, compile_prompt
from knowledge.replay import replay_session
from knowledge.retrieve import assemble_context
from knowledge.router.guarded_route import guarded_route
from knowledge.state import validate_state

logger = logging.getLogger("knowledge.api")
app = FastAPI(title="Knowledge & Routing Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ContextRequest(BaseModel):
    task: str = Field(..., min_length=1, max_length=2000)
    kinds: Optional[List[str]] = None
    mode: Optional[str] = "hybrid_rerank"


class RouteRequest(BaseModel):
    session_id: str
    task: str = Field(..., min_length=1, max_length=2000)
    node: str = "developer"
    num_files: int = 1
    has_new_api: bool = False


class UsagePayload(BaseModel):
    session_id: str
    ticket_id: Optional[str] = ""
    node: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    retry_count: int = 0
    p_hard: float = 0.0


class PromptCompileRequest(BaseModel):
    state: Dict[str, Any]
    node: str = "developer"


class GuardRequest(BaseModel):
    code: str
    language: str = "ts"
    path: Optional[str] = None
    session_id: Optional[str] = None
    node: Optional[str] = None
    index: Optional[Dict[str, Optional[int]]] = None


class EscalateRequest(BaseModel):
    state: Dict[str, Any]
    reason: str
    session_id: Optional[str] = None
    send: bool = False


class PipelineRequest(BaseModel):
    ticket: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    workspace: Optional[str] = None
    inject_hallucination: bool = False
    inject_failure: bool = False


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return DASHBOARD_HTML


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/context")
def get_context(req: ContextRequest) -> Dict[str, Any]:
    res = assemble_context(req.task, kinds=req.kinds, mode=req.mode or "hybrid_rerank")
    return {
        "context": res.context,
        "files": res.files,
        "token_estimate": res.token_count,
        "latency_ms": round(res.latency_ms, 2),
    }


@app.post("/prompt/compile")
def prompt_compile(req: PromptCompileRequest) -> CompiledPrompt:
    check = validate_state(req.state)
    if check.view is None:
        raise HTTPException(status_code=422, detail=check.errors)
    lessons = (
        lookup_lessons(check.view.compiler_error_trace or "")
        if check.view.retry_count > 0
        else []
    )
    return compile_prompt(check.view, req.node, lessons=lessons)


@app.post("/pipeline/run")
def pipeline_run(req: PipelineRequest) -> Dict[str, Any]:
    return run_pipeline(
        req.ticket,
        session_id=req.session_id,
        workspace=req.workspace,
        inject_hallucination=req.inject_hallucination,
        inject_failure=req.inject_failure,
    )


@app.get("/pipeline/runs")
def pipeline_runs(limit: int = Query(20, ge=1, le=100)) -> Dict[str, Any]:
    return {"runs": list_runs(limit)}


@app.get("/pipeline/{session_id}")
def pipeline_get(session_id: str) -> Dict[str, Any]:
    run = get_run(session_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


@app.get("/sessions/{session_id}/replay")
def session_replay(session_id: str, limit: int = Query(200, ge=1, le=1000)) -> Dict[str, Any]:
    return replay_session(session_id, limit=limit)


@app.post("/guard/symbols")
def guard_symbols(req: GuardRequest) -> GuardReport:
    return check_symbols(req.code, req.language, req.path, req.session_id, req.node, index=req.index)


@app.post("/escalate")
def escalate(req: EscalateRequest) -> Dict[str, Any]:
    check = validate_state(req.state)
    if check.view is None:
        raise HTTPException(status_code=422, detail=check.errors)
    session_id = req.session_id or check.view.session_id
    packet = build_packet(check.view, req.reason, session_id)
    saved = save_packet(packet)
    notified = notify(packet, send=req.send)
    return {
        "packet_id": packet["packet_id"],
        "saved": saved,
        "notified": notified,
        "slack_payload": to_slack_payload(packet),
    }


@app.get("/escalations")
def escalations(session_id: str = Query(...)) -> Dict[str, Any]:
    return {"escalations": list_packets(session_id)}


@app.post("/route")
def route_task(req: RouteRequest) -> Dict[str, Any]:
    decision = guarded_route(req.session_id, req.task, req.node, req.num_files, req.has_new_api)
    b_status = check_budget(req.session_id)
    return {
        "model": decision.model,
        "p_hard": decision.p_hard,
        "reason": decision.reason,
        "node": decision.node,
        "budget_state": {
            "spent_usd": b_status.spent_usd,
            "limit_usd": b_status.limit_usd,
            "remaining_usd": b_status.remaining_usd,
            "state": b_status.state,
        },
    }


@app.post("/usage")
def log_usage(req: UsagePayload) -> Dict[str, str]:
    rec = UsageRecord(
        session_id=req.session_id, ticket_id=req.ticket_id or "", node=req.node, model=req.model,
        input_tokens=req.input_tokens, output_tokens=req.output_tokens, latency_ms=req.latency_ms,
        retry_count=req.retry_count, p_hard=req.p_hard,
    )
    record_usage(rec)
    return {"status": "recorded"}


@app.get("/metrics/cost")
def get_metrics_cost(session_id: str = Query(...)) -> Dict[str, Any]:
    summary = usage_summary(session_id)
    b = check_budget(session_id)
    return {
        "total_usd": summary["total_usd"],
        "baseline_all_large_usd": summary["baseline_all_large_usd"],
        "saved_usd": summary["saved_usd"],
        "saved_pct": summary["saved_pct"],
        "pricing_verified": summary["pricing_verified"],
        "budget": {"spent_usd": b.spent_usd, "limit_usd": b.limit_usd, "state": b.state},
        "by_node": summary["by_node"],
    }


@app.get("/metrics/scorecard")
def metrics_scorecard(session_id: str = Query(...)) -> Dict[str, Any]:
    return build_scorecard(session_id)


@app.get("/metrics/stream")
async def metrics_stream(request: Request, session_id: str = Query(...)):
    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                data = json.dumps(get_metrics_cost(session_id=session_id))
                yield f": heartbeat\n\ndata: {data}\n\n"
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            pass

    return StreamingResponse(event_generator(), media_type="text/event-stream")


def main() -> None:
    import uvicorn
    from knowledge.config import API_HOST, API_PORT

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host=API_HOST, port=API_PORT)


if __name__ == "__main__":
    main()
