"""
LangGraph Developer Node Integration Example.

Wiring into your graph:
--------------------------------------------------------------------------------
1. Import this developer_node function into your LangGraph workflow:
     from examples.langgraph_developer_node import developer_node
2. Add the node to your StateGraph definition:
     graph.add_node("developer", developer_node)
3. Connect inbound edges (e.g. from planner or validator):
     graph.add_edge("planner", "developer")
     graph.add_edge("validator_retry", "developer")
4. Connect outbound edges (e.g. to compiler or unit-test node):
     graph.add_edge("developer", "compiler")
5. Ensure the state dictionary conforms to SDLCState:
     - session_id, ticket_id
     - current_task: {title, description, target_files}
     - retry_count, compiler_error_trace
6. The node will automatically:
     - Call build_node_inputs() for hybrid-retrieved contracts
     - Select the optimal model tier via DifficultyRouter
     - Track token consumption and dollar spend with @track_node
     - Write only 'proposal' code fields into state, never mutating metadata.
--------------------------------------------------------------------------------
"""

import copy
from typing import Any, Dict

from knowledge.adapter import build_node_inputs
from knowledge.metering.tracker import track_node


@track_node("developer")
def mock_llm_generate(prompt: str, model: str, **kwargs) -> tuple:
    """Simulated LLM call wrapped with usage tracking."""
    generated_code = f"// Code proposal generated for prompt ({len(prompt)} chars)\nexport const patch = true;"
    usage = {
        "model": model,
        "input_tokens": max(50, len(prompt) // 4),
        "output_tokens": 120,
    }
    return generated_code, usage


def developer_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """LangGraph-compliant node executing code generation."""
    new_state = copy.deepcopy(state)

    # 1. Fetch retrieval contracts and model routing
    inputs = build_node_inputs(new_state, node="developer")
    context = inputs["context"]
    model = inputs["model"] or "claude-3-5-sonnet-20241022"

    # 2. Build model prompt
    curr_task = new_state.get("current_task", {})
    title = curr_task.get("title", "")
    desc = curr_task.get("description", "")
    err = new_state.get("compiler_error_trace", "")

    prompt_parts = [
        f"Task: {title}",
        f"Description: {desc}",
        context,
    ]
    if new_state.get("retry_count", 0) > 0 and err:
        prompt_parts.append(f"Previous Error Trace:\n{err}")

    prompt = "\n\n".join(filter(None, prompt_parts))

    # 3. Call LLM
    proposal, _ = mock_llm_generate(
        prompt,
        model=model,
        session_id=new_state.get("session_id", "default"),
        ticket_id=new_state.get("ticket_id", ""),
        retry_count=new_state.get("retry_count", 0),
        p_hard=inputs.get("p_hard", 0.0),
    )

    # 4. LLM nodes write proposals only
    new_state["proposal"] = {
        "code": proposal,
        "model_used": model,
        "retrieved_files": inputs["files"],
    }

    return new_state
