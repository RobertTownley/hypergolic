from unittest.mock import patch

from hypergolic.harness.primitives.bundles import OutputSchema, Workflow, WorkflowState


def _make_workflow(prompt_path: str | None = None, state_prompt_path: str | None = None) -> Workflow:
    return Workflow(
        id="wf-1",
        name="Test",
        description="",
        prompt_path=prompt_path,
        initial_state="s1",
        states=[
            WorkflowState(
                id="s1",
                name="Start",
                prompt_path=state_prompt_path,
                output_schemas=[OutputSchema(outcome="done", next_state=None, schema={})],
            )
        ],
    )


def test_get_prompt_content_not_in_whitelist(api_client):
    with patch("hypergolic.workflows.router.resolve_workflows", return_value=[_make_workflow("/allowed/prompt.md")]):
        resp = api_client.get("/api/workflows/prompt-content", params={"path": "/not/allowed.md"})
    assert resp.status_code == 404
    assert "not found" in resp.json()["detail"]
