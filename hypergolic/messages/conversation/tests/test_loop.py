from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hypergolic.enums import SessionStatus
from hypergolic.messages.conversation.loop import create_message
from tests._factories import build_assistant_message, build_session
from tests.conftest import make_project, make_session


def _seed(sid="s1", parent_id=None):
    make_project("p1", "Proj", "/tmp/p")
    if parent_id:
        make_session("p1", parent_id)
    make_session("p1", sid, parent_id=parent_id)


def _make_session(sid="s1", parent_id=None):
    return build_session(sid=sid, project_id="p1", project_path="/tmp/p", parent_id=parent_id)


def _make_response(stop_reason="end_turn"):
    return build_assistant_message(stop_reason, text="Done")


async def test_loop_breaks_on_terminal_status_after_tool_use(broadcast):
    _seed("child", parent_id="parent")
    session = _make_session("child", parent_id="parent")

    tool_use_response = _make_response(stop_reason="tool_use")
    stream_call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal stream_call_count
        stream_call_count += 1
        return tool_use_response

    with (
        patch("hypergolic.messages.conversation.loop.frozen_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.live_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.persist_messages", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.persist_agent_message", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.maybe_generate_description"),
        patch("hypergolic.messages.conversation.loop.should_truncate", return_value=False),
        patch("hypergolic.messages.conversation.loop.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.load_session_messages", return_value=[]),
        patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(side_effect=mock_stream)),
        patch("hypergolic.messages.conversation.loop.dispatch_stop_reason", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.aget_session_status", new=AsyncMock(return_value=SessionStatus.CONCLUDED)),
        patch("hypergolic.messages.conversation.loop.finish_child_turn", new=AsyncMock(return_value=False)),
    ):
        result = await create_message(
            session=session,
            message={"role": "user", "content": [{"type": "text", "text": "hi"}]},
            broadcast=broadcast,
        )

    assert stream_call_count == 1
    assert result == tool_use_response


async def test_loop_raises_on_null_stop_reason(broadcast):
    _seed("s2")
    session = _make_session("s2")

    null_stop_response = _make_response(stop_reason=None)

    with (
        patch("hypergolic.messages.conversation.loop.frozen_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.live_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.persist_messages", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.persist_agent_message", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.maybe_generate_description"),
        patch("hypergolic.messages.conversation.loop.should_truncate", return_value=False),
        patch("hypergolic.messages.conversation.loop.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.load_session_messages", return_value=[]),
        patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(return_value=null_stop_response)),
        patch("hypergolic.messages.conversation.loop.aget_session_status", new=AsyncMock(return_value=SessionStatus.THINKING)),
    ):
        with pytest.raises(RuntimeError, match="no stop_reason"):
            await create_message(
                session=session,
                message={"role": "user", "content": [{"type": "text", "text": "hi"}]},
                broadcast=broadcast,
            )


async def test_loop_continues_when_status_is_not_terminal(broadcast):
    _seed("s1")
    session = _make_session("s1")

    tool_use_response = _make_response(stop_reason="tool_use")
    end_turn_response = _make_response(stop_reason="end_turn")
    stream_call_count = 0

    async def mock_stream(*args, **kwargs):
        nonlocal stream_call_count
        stream_call_count += 1
        if stream_call_count == 1:
            return tool_use_response
        return end_turn_response

    with (
        patch("hypergolic.messages.conversation.loop.frozen_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.live_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.persist_messages", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.persist_agent_message", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.maybe_generate_description"),
        patch("hypergolic.messages.conversation.loop.should_truncate", return_value=False),
        patch("hypergolic.messages.conversation.loop.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.load_session_messages", return_value=[]),
        patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(side_effect=mock_stream)),
        patch("hypergolic.messages.conversation.loop.dispatch_stop_reason", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.aget_session_status", new=AsyncMock(return_value=SessionStatus.TOOL_USE)),
        patch("hypergolic.messages.conversation.loop.finish_child_turn", new=AsyncMock(return_value=False)),
    ):
        result = await create_message(
            session=session,
            message={"role": "user", "content": [{"type": "text", "text": "hi"}]},
            broadcast=broadcast,
        )

    assert stream_call_count == 2
    assert result == end_turn_response


async def test_resumed_turn_persists_no_new_message(broadcast):
    _seed("s3")
    session = _make_session("s3")

    with (
        patch("hypergolic.messages.conversation.loop.frozen_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.live_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.persist_messages", new=AsyncMock()) as mock_persist,
        patch("hypergolic.messages.conversation.loop.persist_agent_message", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.maybe_generate_description") as mock_describe,
        patch("hypergolic.messages.conversation.loop.should_truncate", return_value=False),
        patch("hypergolic.messages.conversation.loop.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.load_session_messages", return_value=[]),
        patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(return_value=_make_response())),
        patch("hypergolic.messages.conversation.loop.dispatch_stop_reason", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.aget_session_status", new=AsyncMock(return_value=SessionStatus.THINKING)),
        patch("hypergolic.messages.conversation.loop.finish_child_turn", new=AsyncMock(return_value=False)),
    ):
        await create_message(
            session=session, message=None, broadcast=broadcast,
        )

    mock_persist.assert_not_called()
    mock_describe.assert_not_called()


def _child_turn_patches(
    stack, responses, persist, finish, *, dispatch_effect=None, status=SessionStatus.TOOL_USE,
):
    loop = "hypergolic.messages.conversation.loop"
    for target, value in {
        "frozen_prompt_blocks": AsyncMock(return_value=[]),
        "live_prompt_blocks": AsyncMock(return_value=[]),
        "persist_messages": persist,
        "persist_agent_message": AsyncMock(),
        "maybe_generate_description": AsyncMock(),
        "should_truncate": lambda _sid: False,
        "set_session_status_and_broadcast": AsyncMock(),
        "load_session_messages": lambda _sid: [],
        "stream_response": AsyncMock(side_effect=lambda *a, **k: responses.pop(0)),
        "dispatch_stop_reason": AsyncMock(side_effect=dispatch_effect),
        "aget_session_status": AsyncMock(return_value=status),
        "finish_child_turn": finish,
        "schedule_turn_compaction": lambda *a: None,
    }.items():
        stack.enter_context(patch(f"{loop}.{target}", new=value))


async def test_a_child_that_concludes_ends_its_turn_after_that_batch(broadcast):
    import asyncio
    from contextlib import ExitStack

    from hypergolic.dispatch.state import (
        _conclusions,
        _pending_dispatches,
        record_conclusion,
    )
    from hypergolic.harness.primitives.conclusion import Conclusion

    session = _make_session("child", parent_id="parent")
    _pending_dispatches["child"] = asyncio.get_running_loop().create_future()

    async def conclude(*_args):
        record_conclusion("child", Conclusion("success", {"status": "success"}))

    responses = [_make_response("tool_use"), _make_response("tool_use")]
    persist, finish = AsyncMock(), AsyncMock()
    try:
        with ExitStack() as stack:
            _child_turn_patches(stack, responses, persist, finish, dispatch_effect=conclude)
            await create_message(session=session, message=None, broadcast=broadcast)
    finally:
        _pending_dispatches.clear()
        _conclusions.clear()
    assert len(responses) == 1
    persist.assert_not_awaited()
    finish.assert_awaited_once()


async def test_a_child_that_skips_conclude_gets_one_reminder_turn(broadcast):
    import asyncio
    from contextlib import ExitStack

    from hypergolic.dispatch.lifecycle import CONCLUDE_REMINDER
    from hypergolic.dispatch.state import _pending_dispatches

    session = _make_session("child", parent_id="parent")
    _pending_dispatches["child"] = asyncio.get_running_loop().create_future()
    responses = [_make_response("end_turn"), _make_response("end_turn"), _make_response("end_turn")]
    persist, finish = AsyncMock(), AsyncMock()
    try:
        with ExitStack() as stack:
            _child_turn_patches(stack, responses, persist, finish)
            await create_message(session=session, message=None, broadcast=broadcast)
    finally:
        _pending_dispatches.clear()
    assert len(responses) == 1
    persist.assert_awaited_once()
    assert persist.await_args is not None
    sent = persist.await_args.kwargs["messages"][0]["content"][0]["text"]
    assert sent == CONCLUDE_REMINDER
    finish.assert_awaited_once()


async def test_a_child_stopped_mid_turn_skips_the_reminder(broadcast):
    import asyncio
    from contextlib import ExitStack

    from hypergolic.dispatch.state import _pending_dispatches

    session = _make_session("child", parent_id="parent")
    _pending_dispatches["child"] = asyncio.get_running_loop().create_future()
    responses = [_make_response("tool_use"), _make_response("end_turn")]
    persist, finish = AsyncMock(), AsyncMock()
    try:
        with ExitStack() as stack:
            _child_turn_patches(stack, responses, persist, finish, status=SessionStatus.CONCLUDED)
            await create_message(session=session, message=None, broadcast=broadcast)
    finally:
        _pending_dispatches.clear()
    assert len(responses) == 1
    persist.assert_not_awaited()
    assert finish.await_args is not None
    assert finish.await_args.kwargs == {"stopped": True}


async def test_loop_keeps_messages_in_memory_across_tool_iterations(broadcast):
    _seed("s-mem")
    session = _make_session("s-mem")
    tool_resp = _make_response(stop_reason="tool_use")
    end_resp = _make_response(stop_reason="end_turn")
    responses = [tool_resp, end_resp]
    seen_messages = []

    async def mock_stream(_client, _session, _prompt, _schemas, msgs, *_rest):
        seen_messages.append(list(msgs))
        return responses.pop(0)

    load_mock = AsyncMock()

    def load_once(_sid: str):
        load_mock(_sid)
        return [{"role": "user", "content": [{"type": "text", "text": "start"}]}]

    tool_result_msg = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}

    with (
        patch("hypergolic.messages.conversation.loop.frozen_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.live_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.persist_messages", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.persist_agent_message", new=AsyncMock(return_value="m1")),
        patch("hypergolic.messages.conversation.loop.maybe_generate_description", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.should_truncate", return_value=False),
        patch("hypergolic.messages.conversation.loop.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.load_session_messages", side_effect=load_once),
        patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(side_effect=mock_stream)),
        patch("hypergolic.messages.conversation.loop.dispatch_stop_reason", new=AsyncMock(side_effect=[[tool_result_msg], []])),
        patch("hypergolic.messages.conversation.loop.aget_session_status", new=AsyncMock(return_value=SessionStatus.TOOL_USE)),
        patch("hypergolic.messages.conversation.loop.finish_child_turn", new=AsyncMock(return_value=False)),
        patch("hypergolic.messages.conversation.loop.schedule_turn_compaction"),
    ):
        await create_message(session=session, message=None, broadcast=broadcast)

    assert load_mock.call_count == 1
    assert len(seen_messages) == 2
    assert [m["role"] for m in seen_messages[0]] == ["user"]
    assert [m["role"] for m in seen_messages[1]] == ["user", "assistant", "user"]


async def test_context_reset_falls_back_to_db_should_truncate(broadcast):
    _seed("s-ctx")
    session = _make_session("s-ctx")
    tool_resp = _make_response(stop_reason="tool_use")
    end_resp = _make_response(stop_reason="end_turn")
    responses = [tool_resp, end_resp]
    truncate_summary = AsyncMock()
    should_trunc = MagicMock(return_value=False)

    with (
        patch("hypergolic.messages.conversation.loop.frozen_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.live_prompt_blocks", new=AsyncMock(return_value=[])),
        patch("hypergolic.messages.conversation.loop.persist_messages", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.persist_agent_message", new=AsyncMock(return_value="m1")),
        patch("hypergolic.messages.conversation.loop.maybe_generate_description", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.usage_exceeds_threshold", return_value=True),
        patch("hypergolic.messages.conversation.loop.should_truncate", should_trunc),
        patch("hypergolic.messages.conversation.loop.truncate_with_summary", new=truncate_summary),
        patch("hypergolic.messages.conversation.loop.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.messages.conversation.loop.load_session_messages", return_value=[{"role": "user", "content": [{"type": "text", "text": "x"}]}]),
        patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(side_effect=lambda *_a, **_k: responses.pop(0))),
        patch("hypergolic.messages.conversation.loop.dispatch_stop_reason", new=AsyncMock(side_effect=[None, []])),
        patch("hypergolic.messages.conversation.loop.aget_session_status", new=AsyncMock(return_value=SessionStatus.TOOL_USE)),
        patch("hypergolic.messages.conversation.loop.finish_child_turn", new=AsyncMock(return_value=False)),
        patch("hypergolic.messages.conversation.loop.schedule_turn_compaction"),
    ):
        await create_message(session=session, message=None, broadcast=broadcast)

    assert should_trunc.call_count == 2
    truncate_summary.assert_not_awaited()


async def test_loop_refreshes_session_effort_between_steps(broadcast):
    from contextlib import ExitStack

    from hypergolic.sessions import session_rows

    _seed("s-eff")
    session = _make_session("s-eff")
    seen_efforts: list[str | None] = []
    responses = [_make_response("tool_use"), _make_response("end_turn")]

    async def capture_stream(_client, s, *_a, **_k):
        seen_efforts.append(s.effort)
        return responses.pop(0)

    async def flip_effort(*_a, **_k):
        await session_rows.aupdate("s-eff", effort="low")
        return [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]

    with ExitStack() as stack:
        _child_turn_patches(stack, responses, AsyncMock(), AsyncMock())
        stack.enter_context(patch("hypergolic.messages.conversation.loop.stream_response", new=AsyncMock(side_effect=capture_stream)))
        stack.enter_context(patch("hypergolic.messages.conversation.loop.dispatch_stop_reason", new=AsyncMock(side_effect=flip_effort)))
        await create_message(session=session, message=None, broadcast=broadcast)

    assert seen_efforts == [None, "low"]
