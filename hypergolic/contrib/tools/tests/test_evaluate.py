"""Tests for the evaluate tool."""

from typing import Any
from unittest.mock import AsyncMock, patch

from hypergolic.contrib.tools.evaluate import build_evaluate_tool
from hypergolic.dispatch.state import DispatchResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from tests._factories import build_session


def _tool() -> Tool:
    tool = build_evaluate_tool(["generalist", "reviewer"])
    assert tool is not None
    return tool


def _ctx(tmp_path) -> ToolContext:
    session = build_session(project_path=str(tmp_path), worktree_path=str(tmp_path), role="generalist")
    return ToolContext(session=session, broadcast=AsyncMock(), tool_id="evaluate")


def _patched_dispatch():
    return patch(
        "hypergolic.dispatch.runner.dispatch",
        new=AsyncMock(return_value=DispatchResult(outcome="success", conclusion="ok")),
    )


async def _call(tool: Tool, tmp_path, **kwargs):
    schema: Any = tool.input_schema
    assert schema is not None and tool.run is not None
    return await tool.run(schema(**kwargs), _ctx(tmp_path))


async def _run(tmp_path, **kwargs):
    with _patched_dispatch() as mock_dispatch:
        result = await _call(_tool(), tmp_path, **kwargs)
    return result, mock_dispatch


def test_empty_role_list_returns_none():
    assert build_evaluate_tool([]) is None


async def test_conducted_child_defaults_to_generalist_without_rules_prompt(tmp_path):
    result, mock_dispatch = await _run(tmp_path, prompt="x")
    assert not result.is_error
    kw = mock_dispatch.call_args[1]
    assert kw["role"] == "generalist" and kw["dispatch_prompt"] is None
    assert kw["child"] is True and kw["wait"] is True and kw["conducted"] is True


async def test_takes_a_role_dispatch_cannot_target(tmp_path):
    result, mock_dispatch = await _run(tmp_path, role="reviewer", prompt="x")
    assert not result.is_error and mock_dispatch.call_args[1]["role"] == "reviewer"


async def test_role_prompt_replaces_the_child_roles_prompt(tmp_path):
    (tmp_path / "p.md").write_text("new")
    with _patched_dispatch() as mock_dispatch, patch(
        "hypergolic.contrib.tools.child_session.snapshot_app_for", return_value=None,
    ), patch("hypergolic.contrib.tools.child_session.overridden_app") as overridden:
        result = await _call(_tool(), tmp_path, role="reviewer", prompt="x", role_prompt=str(tmp_path / "p.md"))
    assert not result.is_error
    assert overridden.call_args[0][1] == {"role_prompts": {"reviewer": "new"}}
    assert mock_dispatch.call_args[1]["app_overrides"] == {"role_prompts": {"reviewer": "new"}}


async def test_unreadable_role_prompt_is_an_error(tmp_path):
    result, mock_dispatch = await _run(tmp_path, role="reviewer", prompt="x", role_prompt=str(tmp_path / "missing.md"))
    assert result.is_error
    mock_dispatch.assert_not_called()


async def test_role_prompt_outside_readable_paths_is_refused(tmp_path):
    result, mock_dispatch = await _run(tmp_path, role="reviewer", prompt="x", role_prompt="/etc/hostname")
    assert result.is_error and "readable" in result.content[0]["text"]
    mock_dispatch.assert_not_called()


async def test_base_and_app_pin_are_exclusive(tmp_path):
    result, mock_dispatch = await _run(tmp_path, prompt="x", base="main", pins={"app": "abc123"})
    assert result.is_error and "base" in result.content[0]["text"]
    mock_dispatch.assert_not_called()


async def test_reply_drives_a_conducted_child(tmp_path):
    reply = AsyncMock(return_value=DispatchResult(
        outcome="ended_turn", conclusion="", reply_text="next?", child_session_id="c-1", conducted=True,
    ))
    with patch("hypergolic.dispatch.runner.reply_to_child", new=reply):
        result = await _call(_tool(), tmp_path, reply="c-1", prompt="go on")
    assert not result.is_error and "evaluate --reply c-1" in result.content[0]["text"]
    reply.assert_awaited_once()
