from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from anthropic.types import MessageParam

from hypergolic.enums import SessionStatus
from hypergolic.messages.conversation.loop import create_message
from tests._factories import build_assistant_message, build_session
from tests.conftest import make_project, make_session

LOOP = "hypergolic.messages.conversation.loop"
USER_MESSAGE: MessageParam = {"role": "user", "content": [{"type": "text", "text": "hi"}]}


@pytest.fixture
def stubs():
    with ExitStack() as stack:
        def stub(name, **kwargs):
            return stack.enter_context(patch(f"{LOOP}.{name}", **kwargs))

        stub("frozen_prompt_blocks", new=AsyncMock(return_value=[]))
        stub("live_prompt_blocks", new=AsyncMock(return_value=[]))
        stub("persist_agent_message", new=AsyncMock())
        stub("should_truncate", return_value=False)
        stub("set_session_status_and_broadcast", new=AsyncMock())
        stub("load_session_messages", return_value=[])
        stub("dispatch_stop_reason", new=AsyncMock())
        stub("auto_conclude_if_needed", new=AsyncMock(return_value=False))
        yield SimpleNamespace(
            persist_messages=stub("persist_messages", new=AsyncMock()),
            describe=stub("maybe_generate_description"),
            stream=stub("stream_response", new=AsyncMock()),
            status=stub("get_session_status", return_value=SessionStatus.THINKING),
        )


def _response(stop_reason="end_turn"):
    return build_assistant_message(stop_reason, text="Done")


async def _turn(broadcast, message: MessageParam | None = USER_MESSAGE):
    make_project("p1", "Proj", "/tmp/p")
    make_session("p1", "s1")
    session = build_session(sid="s1", project_id="p1", project_path="/tmp/p")
    return await create_message(session=session, message=message, broadcast=broadcast)


async def test_loop_breaks_on_terminal_status_after_tool_use(stubs, broadcast):
    stubs.stream.return_value = _response("tool_use")
    stubs.status.return_value = SessionStatus.CONCLUDED

    assert await _turn(broadcast) is stubs.stream.return_value
    assert stubs.stream.await_count == 1


async def test_loop_raises_on_null_stop_reason(stubs, broadcast):
    stubs.stream.return_value = _response(None)

    with pytest.raises(RuntimeError, match="no stop_reason"):
        await _turn(broadcast)


async def test_loop_continues_when_status_is_not_terminal(stubs, broadcast):
    end_turn = _response()
    stubs.stream.side_effect = [_response("tool_use"), end_turn]
    stubs.status.return_value = SessionStatus.TOOL_USE

    assert await _turn(broadcast) is end_turn
    assert stubs.stream.await_count == 2


async def test_resumed_turn_persists_no_new_message(stubs, broadcast):
    stubs.stream.return_value = _response()

    await _turn(broadcast, message=None)

    stubs.persist_messages.assert_not_called()
    stubs.describe.assert_not_called()
