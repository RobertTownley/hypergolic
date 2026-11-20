"""`run_in_project_sandbox`: custom tools exec in the agent's own sandbox."""
from unittest.mock import AsyncMock, patch

from hypergolic import run_in_project_sandbox
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.sandbox.model.containers import Container
from hypergolic.sandbox.model.sandbox import ProjectSandbox
from tests._factories import build_session

MOD = "hypergolic.sandbox.tool.project_exec"


def _sandbox() -> ProjectSandbox:
    return ProjectSandbox(
        id="proj-exec",
        containers=[
            Container(id="dev", image="python:3.12"),
            Container(id="postgres", image="postgres:16", skip_workspace_mount=True),
        ],
        command_timeout=300,
    )


def _ctx() -> ToolContext:
    return ToolContext(session=build_session(), broadcast=AsyncMock(), tool_id="db_query")


async def _call(*args, **kwargs):
    run = AsyncMock(return_value=ToolResult.text("ok"))
    with (
        patch(f"{MOD}.write_compose", return_value="/tmp/proj-exec.compose.yaml"),
        patch(f"{MOD}.run_in_sandbox", run),
    ):
        result = await run_in_project_sandbox(_ctx(), _sandbox(), "psql -c 1", *args, **kwargs)
    return result, run


async def test_targets_the_cmd_sandbox_not_one_keyed_on_the_calling_tool():
    _, run = await _call()
    kwargs = run.await_args.kwargs
    assert run.await_args.args[1:] == ("/tmp/proj-exec.compose.yaml", "psql -c 1")
    assert kwargs == {
        "container": "dev", "workdir": "/app", "sandbox_id": "cmd", "timeout": 300,
    }


async def test_containers_without_the_workspace_mount_get_no_workdir():
    _, run = await _call(container="postgres")
    assert run.await_args.kwargs["workdir"] is None


async def test_unknown_container_fails_before_starting_anything():
    result, run = await _call(container="redis")
    assert result.is_error and "dev, postgres" in result.content[0]["text"]
    run.assert_not_awaited()
