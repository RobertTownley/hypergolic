import asyncio
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hypergolic.enums import SessionStatus
from hypergolic.websocket.connect import handle_connect
from hypergolic.websocket.schemas import ConnectMessage
from hypergolic.workflows.engine import WorkflowError

CONNECT = "hypergolic.websocket.connect"


@pytest.fixture
def stubs():
    session = MagicMock(id="s-1")
    with ExitStack() as stack:
        def stub(name, **kwargs):
            return stack.enter_context(patch(f"{CONNECT}.{name}", **kwargs))

        stub("maybe_generate_description")
        yield SimpleNamespace(
            notify=AsyncMock(),
            load=stub("load_session", return_value=session),
            create=stub("create_session", return_value=session),
            activate=stub("activate_workflow"),
            persist=stub("persist_messages"),
            run=stub("run_session_turn"),
            set_status=stub("set_session_status_and_broadcast"),
            persist_error_message=stub("persist_error_message"),
            persist_error=stub("persist_error"),
        )


async def _connect(stubs, **fields):
    request = ConnectMessage(message="hello", **fields)
    await handle_connect(request, asyncio.Event(), stubs.notify, AsyncMock(), AsyncMock())


def _error(stubs):
    sent = stubs.notify.call_args.args[0]
    assert sent["type"] == "error"
    return sent["detail"]


async def test_message_persisted_before_turn(stubs):
    order: list[str] = []
    stubs.persist.side_effect = lambda **kw: order.append("persist")
    stubs.run.side_effect = lambda *a, **kw: order.append("run")

    await _connect(stubs, session_id="s-1")

    assert order == ["persist", "run"]
    assert stubs.persist.call_args.kwargs["messages"][0]["role"] == "user"
    assert stubs.run.call_args.args[1] is None


async def test_new_session_is_created_then_run(stubs):
    await _connect(stubs, project_id="p-1", base_branch="main")

    stubs.create.assert_called_once_with(project_id="p-1", base_branch="main", model=None)
    stubs.run.assert_awaited_once()


@pytest.mark.parametrize(("fields", "missing"), [({}, "project_id"), ({"project_id": "p-1"}, "base_branch")])
async def test_new_session_needs_project_and_base_branch(stubs, fields, missing):
    await _connect(stubs, **fields)

    assert missing in _error(stubs)
    stubs.run.assert_not_called()


async def test_workflow_error_is_reported_and_skips_the_turn(stubs):
    stubs.activate.side_effect = WorkflowError("not found")

    await _connect(stubs, session_id="s-1", workflow_id="wf-bad")

    assert "not found" in _error(stubs)
    stubs.run.assert_not_called()


async def test_error_before_a_session_exists_is_only_reported(stubs):
    stubs.load.side_effect = RuntimeError("db fail")

    await _connect(stubs, session_id="s-1")

    assert "db fail" in _error(stubs)
    stubs.persist_error.assert_not_called()


async def test_turn_error_marks_the_session_and_is_persisted(stubs):
    stubs.run.side_effect = RuntimeError("turn fail")

    await _connect(stubs, session_id="s-1")

    assert "turn fail" in _error(stubs)
    assert stubs.set_status.await_args.args[:2] == ("s-1", SessionStatus.ERROR)
    stubs.persist_error_message.assert_called_once()
    stubs.persist_error.assert_called_once()
