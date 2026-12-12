"""Tests for the unified dispatch tool."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from hypergolic import App, Bedrock, Model, Pricing
from hypergolic.contrib.tools.child_session import StartInput
from hypergolic.contrib.tools.dispatch import build_dispatch_tool
from hypergolic.harness.app.state import app_context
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
    return build_session(project_path=str(tmp_path), workspace_path=str(tmp_path), role=role)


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


def test_dispatch_model_enum_lists_configured_models():
    pricing = Pricing(input=2.0, output=8.5, cache_write=2.0, cache_read=0.2)
    models = [
        Model(key="fast", label="Fast One", id="f-1", pricing=pricing),
        Model(key="deep", label="Deep One", id="d-1", provider=Bedrock(), pricing=pricing),
    ]
    with app_context(App(models=models, default_model="fast", utility_model="fast")):
        tool = build_dispatch_tool(["researcher"])
    assert tool is not None
    schema = _input_schema(tool).model_json_schema()
    model_prop = schema["properties"]["model"]
    ref = next(item["$ref"] for item in model_prop["anyOf"] if "$ref" in item)
    assert schema["$defs"][ref.split("/")[-1]]["enum"] == ["fast", "deep"]
    for text in ("`fast` Fast One (Anthropic, $2/$8.5", "`deep` Deep One (Bedrock"):
        assert text in model_prop["description"]
    inp = _make_input(tool, prompt="x", model="deep")
    assert isinstance(inp, StartInput) and inp.model_key == "deep"
    with pytest.raises(ValidationError):
        _make_input(tool, prompt="x", model="sonnet")


async def test_dispatch_effort_enum_and_validation(tmp_path):
    pricing = Pricing(input=2.0, output=8.5, cache_write=2.0, cache_read=0.2)
    models = [
        Model(key="gem", label="Gem", id="gemini-4-neon", pricing=pricing),
        Model(key="fast", label="Fast", id="f-1", pricing=pricing, adaptive_thinking=False),
    ]
    app = App(models=models, default_model="gem", utility_model="fast")
    with app_context(app):
        tool = build_dispatch_tool(["researcher"])
        assert tool is not None
        schema = _input_schema(tool).model_json_schema()
        effort_prop = schema["properties"]["effort"]
        ref = next(item["$ref"] for item in effort_prop["anyOf"] if "$ref" in item)
        assert schema["$defs"][ref.split("/")[-1]]["enum"] == ["low", "medium", "high"]
        with pytest.raises(ValidationError):
            _make_input(tool, prompt="x", effort="max")

        bad = _make_input(tool, prompt="x", model="fast", effort="low")
        res = await _get_run(tool)(bad, _ctx(tmp_path))
        assert res.is_error and "does not support --effort" in res.content[0]["text"]

        good = _make_input(tool, prompt="x", model="gem", effort="high")
        from hypergolic.dispatch.state import DispatchResult

        with patch(
            "hypergolic.dispatch.runner.dispatch",
            new=AsyncMock(return_value=DispatchResult(outcome="success", conclusion="done")),
        ) as mock_dispatch:
            ok = await _get_run(tool)(good, _ctx(tmp_path))
        assert not ok.is_error
        assert mock_dispatch.await_args is not None
        assert mock_dispatch.await_args.kwargs["effort"] == "high"


# ── _render_file_reference ────────────────────────────────────────────────────


def test_attach_references_sends_images_as_image_blocks_before_the_prompt(tmp_path):
    from PIL import Image

    from hypergolic.contrib.tools.child_session import _attach_references

    Image.new("RGB", (4, 4)).save(tmp_path / "shot.png")
    (tmp_path / "notes.md").write_text("hello", encoding="utf-8")
    blocks = _attach_references(
        "look", [str(tmp_path / "shot.png"), str(tmp_path / "notes.md")], _session(tmp_path), True,
    )
    assert [b["type"] for b in blocks] == ["image", "text", "text"]
    assert "'media_type': 'image/png'" in str(blocks[0])
    assert blocks[1] == {"type": "text", "text": "look"}
    assert "hello" in str(blocks[2])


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
