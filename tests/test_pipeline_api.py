import pytest
from fastapi.testclient import TestClient

from knowledge.api import app
from knowledge.contracts import ContextResult
from knowledge.orchestrator import NODE_FLOW, get_run, run_pipeline

EASY_TICKET = "Add a greeting banner to the settings page"


@pytest.fixture(autouse=True)
def _offline_context(monkeypatch):
    # Keep the suite offline: never load the real embedder/reranker.
    monkeypatch.setattr(
        "knowledge.adapter.assemble_context",
        lambda *args, **kwargs: ContextResult(context="", files=[]),
    )
    monkeypatch.setenv("EVENTS_ENABLED", "false")


def test_pipeline_happy_path_routes_small_and_saves(tmp_path):
    report = run_pipeline(EASY_TICKET, workspace=str(tmp_path))
    assert report["status"] == "done"
    assert [n["node"] for n in report["nodes"]] == list(NODE_FLOW)
    assert all(n["status"] == "pass" for n in report["nodes"])
    assert report["model_calls"]["small"] >= 1
    assert report["cost"]["saved_pct"] > 0
    assert (tmp_path / "src" / "feature.ts").is_file()
    assert (tmp_path / "src" / "feature.test.ts").is_file()


def test_pipeline_recovers_hallucinated_imports_on_retry(tmp_path):
    report = run_pipeline(EASY_TICKET, workspace=str(tmp_path), inject_hallucination=True)
    assert report["status"] == "done"
    by_node = {n["node"]: n for n in report["nodes"]}
    for node in ("developer", "qa"):
        assert by_node[node]["status"] == "pass"
        assert by_node[node]["attempts"] == 1
        assert by_node[node]["guard_ok"] is True


def test_pipeline_escalates_after_repeated_failure():
    report = run_pipeline(EASY_TICKET, inject_failure=True)
    assert report["status"] == "escalated"
    assert report["escalation"]["reason"] == "retries_exhausted"
    last = report["nodes"][-1]
    assert last["node"] == "developer"
    assert last["status"] == "escalated"


def test_get_run_and_list_runs_roundtrip(tmp_path):
    report = run_pipeline(EASY_TICKET, session_id="pipeline-registry-test", workspace=str(tmp_path))
    assert get_run("pipeline-registry-test")["status"] == report["status"]


def test_api_dashboard_and_pipeline_endpoints(tmp_path):
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "text/html" in home.headers["content-type"]

    assert client.get("/health").json() == {"status": "ok"}

    run = client.post(
        "/pipeline/run",
        json={"ticket": EASY_TICKET, "session_id": "api-run-1", "workspace": str(tmp_path)},
    )
    assert run.status_code == 200
    body = run.json()
    assert body["status"] == "done"
    assert body["session_id"] == "api-run-1"

    fetched = client.get("/pipeline/api-run-1")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == "api-run-1"

    runs = client.get("/pipeline/runs").json()["runs"]
    assert any(r["session_id"] == "api-run-1" for r in runs)

    assert client.get("/pipeline/does-not-exist").status_code == 404


def test_api_route_and_guard_endpoints():
    client = TestClient(app)

    routed = client.post(
        "/route",
        json={"session_id": "api-route-1", "task": "fix a typo in the footer", "node": "developer"},
    )
    assert routed.status_code == 200
    assert routed.json()["model"]

    guarded = client.post(
        "/guard/symbols",
        json={
            "code": "import { missing } from './x';\nexport function run(): string { return missing(); }",
            "language": "ts",
            "path": "src/x.ts",
            "index": {"run": 0},
        },
    )
    assert guarded.status_code == 200
    assert guarded.json()["ok"] is False
