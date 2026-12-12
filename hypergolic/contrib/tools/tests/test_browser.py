"""Tests for hypergolic.contrib.tools.browser."""

from __future__ import annotations

import json
import shlex
from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.contrib.tools.browser import (
    BrowserCaptureInput,
    BrowserScene,
    make_browser_tool,
)
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.sandbox.model.containers import Container
from hypergolic.sandbox.model.sandbox import ProjectSandbox
from tests._factories import build_session

MOD = "hypergolic.contrib.tools.browser"


def _sandbox() -> ProjectSandbox:
    return ProjectSandbox(
        id="ui-sb",
        containers=[Container(id="dev", image="python:3.14")],
    )


def _ctx(tool_id: str = "preview_ui") -> ToolContext:
    return ToolContext(session=build_session(), broadcast=AsyncMock(), tool_id=tool_id)


def test_make_browser_tool_requires_exactly_one_target():
    with pytest.raises(ValueError, match=r"exactly one of 'url' or 'static_dir'"):
        make_browser_tool(
            id="preview_ui",
            name="Preview UI",
            description="Preview",
            sandbox=_sandbox(),
        )
    with pytest.raises(ValueError, match=r"exactly one of 'url' or 'static_dir'"):
        make_browser_tool(
            id="preview_ui",
            name="Preview UI",
            description="Preview",
            sandbox=_sandbox(),
            url="http://localhost:5173/",
            static_dir="/app/dist",
        )


async def test_named_scene_builds_expected_sandbox_command():
    tool = make_browser_tool(
        id="preview_ui",
        name="Preview UI",
        description="Render sandbox UI offline",
        sandbox=_sandbox(),
        static_dir="/app/hypergolic/ui_dist",
        fixture="/app/assets/screenshots.json",
        viewport=(1600, 1000),
        dpr=2.0,
        hide_scrollbars=True,
        build_command="pnpm --dir /app/ui run build",
        scenes={
            "session": BrowserScene(
                description="Main session view",
                steps=[{"wait": 500}, {"shot": "session"}],
            ),
        },
    )

    run_mock = AsyncMock(return_value=ToolResult.text("shot: /tmp/hg-browser-shots/session.png"))
    with patch(f"{MOD}.run_in_project_sandbox", run_mock):
        assert tool.run is not None
        res = await tool.run(BrowserCaptureInput(scene="session", build=True), _ctx())

    assert not res.is_error
    assert run_mock.await_args is not None
    cmd = run_mock.await_args.args[2]
    assert cmd.startswith("pnpm --dir /app/ui run build && ")
    browser_part = cmd.split(" && ", 1)[1]
    tokens = shlex.split(browser_part)
    assert tokens[0].startswith("PYTHONPATH=")
    assert tokens[1:4] == ["python3", "-m", "browser"]
    assert "--static-dir=/app/hypergolic/ui_dist" in tokens
    assert "--fixture=/app/assets/screenshots.json" in tokens
    assert "--ws-scene=session" in tokens
    assert "--size=1600x1000" in tokens
    assert "--hide-scrollbars" in tokens
    steps_args = [t.split("=", 1)[1] for t in tokens if t.startswith("--steps=")]
    assert [json.loads(s) for s in steps_args] == [[{"wait": 500}, {"shot": "session"}]]


async def test_url_override_keeps_fixture_and_scene_override_sets_ws_scene():
    tool = make_browser_tool(
        id="preview_ui",
        name="Preview UI",
        description="Preview",
        sandbox=_sandbox(),
        static_dir="/app/dist",
        fixture="/app/fix.json",
        scenes={
            "custom": BrowserScene(
                steps=[{"wait": 100}],
                fixture_override={"ws": {"custom": ["f1"]}},
            ),
        },
    )
    run_mock = AsyncMock(return_value=ToolResult.text("ok"))
    with patch(f"{MOD}.run_in_project_sandbox", run_mock):
        assert tool.run is not None
        await tool.run(
            BrowserCaptureInput(
                scene="custom",
                url="http://localhost:5173/",
                steps='[{"shot": "after"}]',
            ),
            _ctx(),
        )

    assert run_mock.await_args is not None
    tokens = shlex.split(run_mock.await_args.args[2])
    assert "--url=http://localhost:5173/" in tokens
    assert "--fixture=/app/fix.json" in tokens
    assert "--ws-path=/ws" in tokens
    assert "--api-prefix=/api/" in tokens
    assert "--ws-scene=custom" in tokens
    steps_args = [t.split("=", 1)[1] for t in tokens if t.startswith("--steps=")]
    assert steps_args == ['[{"wait": 100}]', '[{"shot": "after"}]']


async def test_scene_with_only_scene_fixture_override_passes_ws_scene():
    tool = make_browser_tool(
        id="preview_ui",
        name="Preview UI",
        description="Preview",
        sandbox=_sandbox(),
        url="http://localhost:5173/",
        scenes={
            "modal": BrowserScene(
                steps=[{"shot": "modal"}],
                ws_scene="modal-ws",
                fixture_override={"ws": {"modal-ws": ["frame"]}},
            ),
        },
    )
    run_mock = AsyncMock(return_value=ToolResult.text("ok"))
    with patch(f"{MOD}.run_in_project_sandbox", run_mock):
        assert tool.run is not None
        await tool.run(BrowserCaptureInput(scene="modal"), _ctx())

    assert run_mock.await_args is not None
    tokens = shlex.split(run_mock.await_args.args[2])
    assert "--ws-scene=modal-ws" in tokens
    assert any(t.startswith("--fixture-override=") for t in tokens)


async def test_list_scenes_and_unknown_scene_errors():
    tool = make_browser_tool(
        id="preview_ui",
        name="Preview UI",
        description="Preview",
        sandbox=_sandbox(),
        url="http://localhost:5173/",
        scenes={"home": [{"shot": "home"}]},
    )
    assert tool.run is not None

    listed = await tool.run(BrowserCaptureInput(list_scenes=True), _ctx())
    assert "home" in listed.first_text()

    bad = await tool.run(BrowserCaptureInput(scene="missing"), _ctx())
    assert bad.is_error
    assert "Unknown scene 'missing'" in bad.first_text()

    no_build = await tool.run(BrowserCaptureInput(build=True), _ctx())
    assert no_build.is_error
    assert "no build_command" in no_build.first_text()
