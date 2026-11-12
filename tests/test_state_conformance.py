"""Offline conformance tests for knowledge.state."""
import copy

from knowledge.state import normalize_keys, validate_state

SESSION = "11111111-1111-1111-1111-111111111111"
TASK_ID = "22222222-2222-2222-2222-222222222222"


def sample() -> dict:
    task = {
        "id": TASK_ID,
        "title": "Add primary button",
        "description": "Render a PrimaryButton in Card",
        "target_files": ["src/ui/Card.tsx"],
        "dependencies": [],
        "status": "PENDING",
    }
    return {
        "ticket_id": "T-100",
        "session_id": SESSION,
        "original_prompt": "add a primary button to the card",
        "workspace_dir": "/tmp/workspace",
        "task_queue": [copy.deepcopy(task)],
        "current_task": copy.deepcopy(task),
        "current_file_modifications": [],
        "retry_count": 0,
        "graph_status": "CODING",
    }


def test_valid_sample_passes_strict():
    check = validate_state(sample(), strict=True)
    assert check.ok
    assert check.errors == []
    assert check.state is not None
    assert check.view is not None
    assert check.view.task_title == "Add primary button"
    assert check.view.graph_status == "CODING"


def test_camel_case_normalized():
    data = {
        "ticketId": "T-101",
        "sessionId": SESSION,
        "originalPrompt": "fix modal",
        "workspaceDir": "/tmp/ws",
        "taskQueue": [{"id": TASK_ID, "title": "fix", "targetFiles": ["ui/Modal.tsx"]}],
        "currentTask": {"id": TASK_ID, "title": "fix", "targetFiles": ["ui/Modal.tsx"]},
        "lastExitCode": 2,
        "retryCount": 1,
        "graphStatus": "TESTING",
    }
    normalized = normalize_keys(data)
    assert normalized["session_id"] == SESSION
    assert normalized["task_queue"][0]["target_files"] == ["ui/Modal.tsx"]
    assert normalized["last_exit_code"] == 2
    check = validate_state(data, strict=True)
    assert check.ok
    assert check.view.retry_count == 1
    assert check.view.last_exit_code == 2


def test_retry_count_four_rejected_strict():
    data = sample()
    data["retry_count"] = 4
    check = validate_state(data, strict=True)
    assert not check.ok
    assert check.state is None
    assert any("retry_count" in err for err in check.errors)


def test_bad_uuid_flagged():
    data = sample()
    data["session_id"] = "not-a-uuid"
    check = validate_state(data, strict=True)
    assert not check.ok
    assert any("session_id" in err for err in check.errors)


def test_unknown_graph_status_flagged():
    data = sample()
    data["graph_status"] = "MELTING"
    check = validate_state(data, strict=True)
    assert not check.ok
    assert any("graph_status" in err for err in check.errors)


def test_lenient_still_gives_a_view():
    data = sample()
    data["retry_count"] = 4
    data["graph_status"] = "MELTING"
    check = validate_state(data, strict=False)
    assert not check.ok
    assert check.state is None
    assert check.view is not None
    assert check.view.session_id == SESSION
    assert check.view.retry_count == 4


def test_missing_current_task_handled():
    data = sample()
    data.pop("current_task")
    check = validate_state(data, strict=True)
    assert check.ok
    assert check.view is not None
    assert check.view.task_title is None
    assert check.view.target_files == []


def test_non_dict_input_never_raises():
    check = validate_state("not a state")
    assert not check.ok
    assert check.errors
