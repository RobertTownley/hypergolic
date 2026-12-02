import asyncio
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
