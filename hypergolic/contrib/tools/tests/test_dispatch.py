"""Tests for the unified dispatch tool."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from hypergolic.contrib.tools.dispatch import build_dispatch_tool
from hypergolic.harness.primitives.results import InputSchema
from hypergolic.harness.primitives.tool import Tool, ToolContext
from tests._factories import build_session


def _input_schema(tool: Tool) -> type[InputSchema]:
    schema = tool.input_schema
    assert schema is not None and issubclass(schema, InputSchema)
    return schema


def _make_input(tool: Tool, **kwargs: Any) -> InputSchema:
    schema = _input_schema(tool)
    return schema(**kwargs)


def _session(tmp_path, role: str = "generalist"):
    return build_session(project_path=str(tmp_path), worktree_path=str(tmp_path), role=role)


def _ctx(tmp_path, broadcast: AsyncMock | None = None) -> ToolContext:
    return ToolContext(
        session=_session(tmp_path),
        broadcast=broadcast or AsyncMock(),
        tool_id="dispatch",
    )


# ── build_dispatch_tool ───────────────────────────────────────────────────────


def test_build_dispatch_tool_empty_role_list_returns_none():
    assert build_dispatch_tool([]) is None


def test_build_dispatch_tool_has_expected_metadata():
    tool = build_dispatch_tool(["researcher"])
    assert tool is not None
    assert tool.id == "dispatch"
    assert tool.name == "Dispatch"
    assert tool.description.strip()


def test_dispatch_input_role_is_enum():
    tool = build_dispatch_tool(["researcher", "reviewer"])
    assert tool is not None
    schema = _input_schema(tool).model_json_schema()
    assert "role" in schema["properties"]


# ── _render_file_reference ────────────────────────────────────────────────────


# ── run_dispatch integration ──────────────────────────────────────────────────


def _get_run(tool):
    # harness Tool has `.run`
    return tool.run


def test_dispatch_role_enum_excludes_invalid_values():
    tool = build_dispatch_tool(["researcher"])
    assert tool is not None
    with pytest.raises(ValidationError):
        _make_input(tool, role="generalist", prompt="x")


# ── child / pins ────────────────────────────────────────────────────────────


# ── dispatch --conclude ─────────────────────────────────────────────────────────


def _child(parent_id: str | None = "s-1"):
    return build_session("c-1", parent_id=parent_id)


async def _conclude(child, *, pending: bool = False, keep_branch: bool = False):
    tool = build_dispatch_tool(["researcher"])
    assert tool is not None
    inp = _make_input(tool, conclude="c-1", keep_branch=keep_branch)
    pending_map = {"c-1": object()} if pending else {}
    with patch("hypergolic.sessions.operations.load_session", return_value=child), patch(
        "hypergolic.dispatch.state._pending_dispatches", pending_map,
    ), patch("hypergolic.dispatch.child_end.end_child", new=AsyncMock()) as end:
        result = await _get_run(tool)(inp, _ctx("/tmp/p"))
    return result, end


async def test_dispatch_conclude_ends_an_idle_child_of_mine():
    result, end = await _conclude(_child(), keep_branch=True)
    assert not result.is_error
    end.assert_awaited_once()
    assert end.call_args.args[0] == "c-1"
    assert end.call_args.kwargs == {"keep_branch": True}


async def test_dispatch_conclude_refuses_another_sessions_child():
    result, end = await _conclude(_child(parent_id="someone-else"))
    assert result.is_error
    end.assert_not_awaited()


async def test_dispatch_conclude_refuses_a_running_child():
    result, end = await _conclude(_child(), pending=True)
    assert result.is_error and "still running" in result.content[0]["text"]
    end.assert_not_awaited()
