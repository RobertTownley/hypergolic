from unittest.mock import patch

from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.sandbox.model.containers import Container, Port
from hypergolic.sandbox.model.egress import Egress
from hypergolic.sandbox.model.sandbox import ProjectSandbox
from hypergolic.sandbox.tool import make_project_sandbox_tool
from tests._factories import build_session


def _multi() -> ProjectSandbox:
    return ProjectSandbox(
        id="proj-multi",
        containers=[
            Container(id="api", image="python:3.12", expose=[Port(container=8000, name="api")]),
            Container(id="frontend", image="node:22"),
        ],
        egress=Egress.Allow(["https://pypi.org"]),
    )


def _single() -> ProjectSandbox:
    return ProjectSandbox(id="proj-single", containers=[Container(id="only", image="alpine")])


def test_multi_container_tool_exposes_required_container_enum():
    tool = make_project_sandbox_tool(_multi())
    assert tool.id == "cmd"
    assert tool.input_schema is not None
    schema = tool.input_schema.model_json_schema()
    assert set(schema["properties"]) == {"container", "command"}
    assert set(schema["required"]) == {"container", "command"}
    enum = schema["$defs"]["ContainerEnum"]["enum"]
    assert enum == ["api", "frontend"]


def test_single_container_tool_omits_container_field():
    tool = make_project_sandbox_tool(_single())
    assert tool.input_schema is not None
    schema = tool.input_schema.model_json_schema()
    assert set(schema["properties"]) == {"command"}


async def test_lazy_start_broadcasts_sandbox_status():
    from unittest.mock import AsyncMock

    from hypergolic.sandbox.manager.types import ExecResult
    from hypergolic.sandbox.tool.exec import run_in_sandbox

    session = build_session()
    broadcast = AsyncMock()
    ctx = ToolContext(session=session, broadcast=broadcast, tool_id="cmd")
    ok = ExecResult(stdout="hi\n", stderr="", returncode=0)

    with (
        patch("hypergolic.sandbox.tool.exec.start_sandbox", new=AsyncMock()) as start,
        patch("hypergolic.sandbox.tool.exec.exec_in_sandbox", new=AsyncMock(return_value=ok)),
    ):
        result = await run_in_sandbox(ctx, "/tmp/compose.yaml", "echo hi")

    assert not result.is_error
    start.assert_awaited_once()
    events = [c.args[0] for c in broadcast.await_args_list]
    assert any(e.type == "sandbox_status_change" and e.content == [{"status": "running"}] for e in events)


async def test_running_sandbox_does_not_broadcast_status():
    from unittest.mock import AsyncMock, MagicMock

    from hypergolic.sandbox.manager.types import ExecResult
    from hypergolic.sandbox.tool.exec import run_in_sandbox

    session = build_session()
    broadcast = AsyncMock()
    ctx = ToolContext(session=session, broadcast=broadcast, tool_id="cmd")
    ok = ExecResult(stdout="hi\n", stderr="", returncode=0)
    running = MagicMock(status="running")

    with (
        patch("hypergolic.sandbox.manager.sandbox_rows.get", new=AsyncMock(return_value=running)),
        patch("hypergolic.sandbox.tool.exec.needs_start", new=MagicMock(return_value=False)),
        patch("hypergolic.sandbox.tool.exec.exec_in_sandbox", new=AsyncMock(return_value=ok)),
    ):
        result = await run_in_sandbox(ctx, "/tmp/compose.yaml", "echo hi")

    assert not result.is_error
    assert all(c.args[0].type != "sandbox_status_change" for c in broadcast.await_args_list)
