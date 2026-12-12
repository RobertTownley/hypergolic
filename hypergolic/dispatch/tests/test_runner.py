import asyncio
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

import hypergolic.dispatch.state as _state
from hypergolic.dispatch.runner import dispatch, send_turn
from hypergolic.dispatch.state import (
    DispatchResult,
    _child_to_parent,
    _pending_dispatches,
    register_turn_runner,
)
from hypergolic.json_types import JsonObject

_FAKE_CHILD_PAYLOAD: JsonObject = {"id": "child-x", "role": "worker"}


@pytest.fixture(autouse=True)
def _no_sandbox_provisioning():
    # Child sessions schedule workspace provisioning on a background thread;
    # stub the sandbox step so it never reaches docker.
    with patch(
        "hypergolic.sandbox.manager.repo_creation.provision_session_repos",
        new=AsyncMock(),
    ):
        yield


def _clear():
    _pending_dispatches.clear()
    _child_to_parent.clear()


async def test_send_turn_raises_without_turn_runner():
    original = _state._turn_runner
    try:
        _state._turn_runner = None
        with pytest.raises(RuntimeError, match="No turn runner registered"):
            await send_turn(
                child_session_id="child-1",
                parent_session_id="parent-1",
                message="hi",
                broadcast=AsyncMock(),
            )
    finally:
        _state._turn_runner = original


async def test_send_turn_resolves_on_conclude():
    _clear()
    resolved = DispatchResult(outcome="success", conclusion="done")

    def fake_runner(session_id, message):
        future = _pending_dispatches.get(session_id)
        if future and not future.done():
            future.set_result(resolved)

    with patch("hypergolic.dispatch.runner._build_child_session_payload", return_value=_FAKE_CHILD_PAYLOAD):
        register_turn_runner(fake_runner)
        result = await send_turn(
            child_session_id="child-ok",
            parent_session_id="parent-ok",
            message="go",
            broadcast=AsyncMock(),
        )
    assert result.outcome == "success"
    assert result.conclusion == "done"
    assert "child-ok" not in _pending_dispatches


async def test_send_turn_emits_dispatch_started():
    _clear()
    resolved = DispatchResult(outcome="success", conclusion="done")
    broadcast = AsyncMock()

    def fake_runner(session_id, message):
        future = _pending_dispatches.get(session_id)
        if future and not future.done():
            future.set_result(resolved)

    with patch("hypergolic.dispatch.runner._build_child_session_payload", return_value=_FAKE_CHILD_PAYLOAD):
        register_turn_runner(fake_runner)
        await send_turn(
            child_session_id="child-bt",
            parent_session_id="parent-bt",
            message="go",
            broadcast=broadcast,
        )

    broadcast.assert_called_once()
    event = broadcast.call_args[0][0]
    assert event.type == "dispatch_started"
    assert event.session_id == "parent-bt"


async def test_send_turn_propagates_cancellation():
    _clear()

    def fake_runner(session_id, message):
        pass

    with patch("hypergolic.dispatch.runner._build_child_session_payload", return_value=_FAKE_CHILD_PAYLOAD), \
         patch("hypergolic.dispatch.runner.schedule_session_sandbox_cleanup"):
        register_turn_runner(fake_runner)

        async def _drive():
            return await send_turn(
                child_session_id="child-cancel",
                parent_session_id="parent-cancel",
                message="hi",
                broadcast=AsyncMock(),
            )

        task = asyncio.create_task(_drive())
        await asyncio.sleep(0)
        task.cancel()

        try:
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            _pending_dispatches.pop("child-cancel", None)
            _child_to_parent.pop("child-cancel", None)


async def test_dispatch_raises_without_turn_runner():
    _clear()
    original = _state._turn_runner
    try:
        _state._turn_runner = None
        with pytest.raises(RuntimeError, match="No turn runner registered"):
            await dispatch(
                parent_session_id="p1",
                content_blocks=[],
                dispatch_prompt="do something",
                broadcast=AsyncMock(),
                role="worker",
            )
    finally:
        _state._turn_runner = original


@pytest.mark.parametrize("project_id,pin", [("p-1", "pin/711835e00000"), ("other", "pin/711835e00000-")])
def test_only_a_child_of_another_project_gets_a_per_child_host_pin(project_id, pin):
    from unittest.mock import MagicMock

    from hypergolic.dispatch import runner
    from tests._factories import build_session

    parent = build_session("p", project_id="p-1")
    app = MagicMock()
    app.find_project.return_value = MagicMock(path="/r")
    with patch.object(runner, "get_app", return_value=app), patch.object(runner, "run_git_command"), patch.object(
        runner, "create_session", side_effect=lambda **kw: kw,
    ):
        made: Any = runner._create_target(
            parent, "generalist", "sonnet", None, True, project_id, {"app": "711835e" + "0" * 33}, None,
            base="main",
        )
    assert made["base_branch"].startswith(pin) and (made["base_branch"] == pin) is (project_id == "p-1")


def test_create_target_inherits_and_adapts_parent_effort():
    from hypergolic import App, Model, Pricing
    from hypergolic.dispatch import runner
    from hypergolic.harness.project import Project
    from tests._factories import build_session

    pricing = Pricing(input=1.0, output=2.0, cache_write=1.0, cache_read=0.1)
    app = App(
        models=[
            Model(key="opus", label="Opus", id="claude-opus", pricing=pricing),
            Model(key="gem", label="Gem", id="gemini-4-neon", pricing=pricing, effort="medium"),
            Model(key="haiku", label="Haiku", id="claude-haiku", pricing=pricing, adaptive_thinking=False),
        ],
        default_model="opus",
        utility_model="haiku",
    )
    app.register_project(Project(id="p-1", name="P", description="d", git_root="/r"))
    parent = build_session("p", project_id="p-1", model="opus", effort="max")

    with patch.object(runner, "get_app", return_value=app), patch.object(
        runner, "create_session", side_effect=lambda **kw: kw,
    ):
        same: Any = runner._create_target(parent, "generalist", None, None, True, None, {}, None)
        clamped: Any = runner._create_target(parent, "generalist", "gem", None, True, None, {}, None)
        dropped: Any = runner._create_target(parent, "generalist", "haiku", None, True, None, {}, None)
        overridden: Any = runner._create_target(
            parent, "generalist", "opus", None, True, None, {}, None, effort="low",
        )
        no_inherit: Any = runner._create_target(
            parent, "generalist", "opus", None, True, None, {}, None, inherit_effort=False,
        )

    assert same["effort"] == "max"
    assert clamped["effort"] == "high"
    assert dropped["effort"] is None
    assert overridden["effort"] == "low"
    assert no_inherit["effort"] is None
