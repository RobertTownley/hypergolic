"""Tests for the evaluate tool."""

from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.contrib.tools.evaluate import build_evaluate_tool
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from tests._factories import build_session
from tests.conftest import make_message, make_project, make_session


def test_empty_role_list_returns_none():
    assert build_evaluate_tool([]) is None


def _tool():
    tool = build_evaluate_tool(["generalist", "reviewer"])
    assert tool is not None
    return tool


def _ctx() -> ToolContext:
    return ToolContext(session=build_session(sid="cond"), broadcast=AsyncMock(), tool_id="evaluate")


@pytest.mark.db
async def test_replay_inherits_source_session_conditions_and_blocks():
    make_project("proj-src", "Src", "/tmp/src")
    sha = "a" * 40
    make_session(
        project_id="proj-src",
        sid="SRC000001",
        role="reviewer",
        model="opus",
        effort="max",
        repo_shas={"app": sha, "harness": "b" * 40},
    )
    img_block = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}}
    txt_block = {"type": "text", "text": "check this screenshot"}
    make_message("SRC000001", role="user", sequence=1, content=[img_block, txt_block])

    tool = _tool()
    assert tool.run is not None
    inp = tool.input_schema.model_validate({"replay": "src000", "model": "haiku", "pins": {"harness": "main"}})
    captured = {}

    async def fake_start(hydrated_inp, ctx, **kwargs):
        captured["inp"] = hydrated_inp
        captured["kwargs"] = kwargs
        return ToolResult.text("started")

    with patch("hypergolic.contrib.tools.evaluate.start_session", side_effect=fake_start):
        result = await tool.run(inp, _ctx())

    assert not result.is_error
    hydrated = captured["inp"]
    assert hydrated.project == "proj-src"
    assert hydrated.role_id == "reviewer"
    assert hydrated.model_key == "haiku"
    assert hydrated.effort_level == "max"
    assert hydrated.pins == {"app": sha, "harness": "main"}
    assert captured["kwargs"]["initial_blocks"] == [img_block, txt_block]
    assert captured["kwargs"]["inherit_effort"] is False


@pytest.mark.db
async def test_replay_explicit_prompt_overrides_opening_blocks():
    make_project("proj-src", "Src", "/tmp/src")
    make_session(
        project_id="proj-src", sid="SRC000002", model="opus", effort="high", repo_shas={"app": "c" * 40},
    )
    make_message("SRC000002", role="user", sequence=1, text="original prompt")

    tool = _tool()
    assert tool.run is not None
    inp = tool.input_schema.model_validate({"replay": "SRC000002", "prompt": "new prompt"})
    captured = {}

    async def fake_start(hydrated_inp, ctx, **kwargs):
        captured["inp"] = hydrated_inp
        captured["kwargs"] = kwargs
        return ToolResult.text("started")

    with patch("hypergolic.contrib.tools.evaluate.start_session", side_effect=fake_start):
        result = await tool.run(inp, _ctx())

    assert not result.is_error
    assert captured["inp"].prompt == "new prompt"
    assert captured["inp"].model_key == "opus"
    assert captured["inp"].effort_level == "high"
    assert captured["kwargs"]["initial_blocks"] is None
    assert captured["kwargs"]["inherit_effort"] is False


@pytest.mark.db
async def test_replay_errors_on_missing_ambiguous_or_incomplete_source():
    make_project("proj-src", "Src", "/tmp/src")
    make_session(project_id="proj-src", sid="DUP001", model="opus", repo_shas={"app": "a" * 40})
    make_session(project_id="proj-src", sid="DUP002", model="opus", repo_shas={"app": "a" * 40})
    make_session(project_id="proj-src", sid="NOSHA01", model="opus", repo_shas={})
    make_session(project_id="proj-src", sid="NOMSG01", model="opus", repo_shas={"app": "a" * 40})
    make_session(project_id="proj-src", sid="BADROLE", role="unknown", model="opus", repo_shas={"app": "a" * 40})
    make_session(project_id="proj-src", sid="BADMOD", model="retired-model", repo_shas={"app": "a" * 40})

    tool = _tool()
    assert tool.run is not None
    cases = [
        ("", "no session matches"),
        ("MISSING", "no session matches"),
        ("DUP", "matches more than one"),
        ("NOSHA01", "no recorded app sha"),
        ("NOMSG01", "no opening user prompt"),
        ("BADROLE", "unregistered role"),
        ("BADMOD", "unconfigured model"),
    ]
    for prefix, expected in cases:
        inp = tool.input_schema.model_validate({"replay": prefix})
        result = await tool.run(inp, _ctx())
        assert result.is_error and expected in result.first_text(), (prefix, result)
