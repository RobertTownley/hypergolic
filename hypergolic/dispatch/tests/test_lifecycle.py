"""Tests for hypergolic.dispatch.lifecycle."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from anthropic.types import Message, TextBlock, Usage

from hypergolic.dispatch.lifecycle import (
    _extract_final_text,
    cancel_child_dispatches,
    fail_dispatch_if_child,
    finish_child_turn,
    needs_conclude_reminder,
)
from hypergolic.dispatch.state import (
    DispatchResult,
    _child_to_parent,
    _conclusions,
    _finalize_on_auto_conclude,
    _pending_dispatches,
    record_conclusion,
)
from hypergolic.enums import SessionStatus
from hypergolic.harness.primitives.conclusion import Conclusion
from tests._factories import build_session


def _clear():
    _pending_dispatches.clear()
    _child_to_parent.clear()
    _finalize_on_auto_conclude.clear()
    _conclusions.clear()


def _make_message(text: str = "hello") -> Message:
    return Message(
        id="msg-1",
        type="message",
        role="assistant",
        content=[TextBlock(type="text", text=text)],
        model="claude-3-5-sonnet-20241022",
        stop_reason="end_turn",
        stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )


# ── _extract_final_text ──────────────────────────────────────────────────


def test_extract_final_text_with_text_block():
    assert "My final answer" in _extract_final_text(_make_message("My final answer"))


def test_extract_final_text_no_text_blocks():
    msg = Message(
        id="m", type="message", role="assistant", content=[],
        model="claude", stop_reason="end_turn", stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )
    assert _extract_final_text(msg) == "<no text content>"


def test_extract_final_text_multiple_blocks():
    msg = Message(
        id="m", type="message", role="assistant",
        content=[TextBlock(type="text", text="A"), TextBlock(type="text", text="B")],
        model="claude", stop_reason="end_turn", stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )
    result = _extract_final_text(msg)
    assert "A" in result and "B" in result


# ── finish_child_turn ───────────────────────────────────────────────────


async def _noop_broadcast(event):
    pass


def _finalize_patches(branch: str | None = "br-1"):
    return (
        patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value=None),
        patch("hypergolic.dispatch.lifecycle._teardown_for_auto_conclude", new=AsyncMock(return_value=branch)),
        patch("hypergolic.dispatch.lifecycle.set_session_status_and_broadcast", new=AsyncMock()),
        patch("hypergolic.dispatch.lifecycle.set_concluded_at"),
        patch("hypergolic.dispatch.lifecycle.schedule_session_sandbox_cleanup"),
        patch("hypergolic.dispatch.lifecycle.release_harness_snapshots"),
    )


async def test_finish_no_parent_drops_the_conclusion():
    _clear()
    record_conclusion("s1", Conclusion("success", {"status": "success"}))
    assert await finish_child_turn("s1", None, _make_message(), _noop_broadcast) is False
    assert "s1" not in _conclusions


async def test_finish_no_pending_future():
    _clear()
    assert await finish_child_turn("s1", "parent-1", _make_message(), _noop_broadcast) is False


async def test_finish_future_already_done():
    _clear()
    try:
        future = asyncio.get_running_loop().create_future()
        future.set_result(DispatchResult(outcome="success", conclusion="done"))
        _pending_dispatches["done-child"] = future
        assert await finish_child_turn("done-child", "parent", _make_message(), _noop_broadcast) is False
    finally:
        _clear()


@pytest.mark.parametrize("status,data", [
    ("success", {"status": "success", "summary": "Shipped"}),
    ("failure", {"status": "failure", "message": "No API key"}),
    ("suppressed", {"status": "suppressed"}),
])
async def test_terminal_conclusion_resolves_with_its_input_and_finalizes(status, data):
    _clear()
    events = []

    async def broadcast(event):
        events.append(event)

    try:
        future = asyncio.get_running_loop().create_future()
        _pending_dispatches["child"] = future
        record_conclusion("child", Conclusion(status, data))
        conducted, teardown, set_status, set_concluded, cleanup, _ = _finalize_patches()
        with conducted, teardown as td, set_status as ss, set_concluded as sc, cleanup as cl, _:
            assert await finish_child_turn("child", "parent-1", _make_message("bye"), broadcast) is True
        dr = future.result()
        assert dr.outcome == status
        assert dr.output == data
        assert dr.auto_concluded is False
        assert dr.workspace_branch == "br-1"
        assert f"status: {status}" in dr.conclusion
        td.assert_awaited_once_with("child", broadcast)
        assert ss.await_args.args[1] == SessionStatus.CONCLUDED
        sc.assert_called_once_with("child")
        cl.assert_called_once_with("child")
        assert [e.type for e in events] == ["dispatch_concluded"]
        assert "child" not in _conclusions
    finally:
        _clear()


async def test_awaiting_reply_keeps_the_child_live():
    from hypergolic.contrib.tools.child_session import _result

    _clear()
    try:
        future = asyncio.get_running_loop().create_future()
        _pending_dispatches["child-ask"] = future
        data = {"status": "awaiting_reply", "message": "Where does this copy appear?"}
        record_conclusion("child-ask", Conclusion("awaiting_reply", data))
        with (
            patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value=None),
            patch("hypergolic.dispatch.lifecycle._teardown_for_auto_conclude") as teardown,
            patch("hypergolic.dispatch.lifecycle.set_session_status_and_broadcast") as set_status,
        ):
            await finish_child_turn("child-ask", "parent-1", _make_message(), _noop_broadcast)
        dr = future.result()
        assert dr.outcome == "ended_turn"
        assert dr.output == data
        dr.child_session_id = "child-ask"
        text = _result(dr).first_text()
        assert "awaiting your reply" in text
        assert "Where does this copy appear?" in text
        teardown.assert_not_called()
        set_status.assert_not_called()
    finally:
        _clear()


async def test_awaiting_reply_finalizes_a_child_nobody_can_reply_to():
    _clear()
    try:
        future = asyncio.get_running_loop().create_future()
        _pending_dispatches["child-4"] = future
        _finalize_on_auto_conclude.add("child-4")
        record_conclusion("child-4", Conclusion("awaiting_reply", {"status": "awaiting_reply", "message": "?"}))
        conducted, teardown, set_status, set_concluded, cleanup, release = _finalize_patches("branch-x")
        with conducted, teardown as td, set_status, set_concluded, cleanup, release:
            assert await finish_child_turn("child-4", "parent-1", _make_message(), _noop_broadcast) is True
        assert future.result().workspace_branch == "branch-x"
        td.assert_awaited_once()
        assert "child-4" not in _finalize_on_auto_conclude
    finally:
        _clear()


async def test_child_that_never_concluded_errors_and_finalizes():
    from hypergolic.contrib.tools.child_session import _result

    _clear()
    try:
        future = asyncio.get_running_loop().create_future()
        _pending_dispatches["child-x"] = future
        conducted, teardown, set_status, set_concluded, cleanup, release = _finalize_patches()
        with conducted, teardown as td, set_status, set_concluded, cleanup, release:
            await finish_child_turn("child-x", "parent-1", _make_message("rambling"), _noop_broadcast)
        dr = future.result()
        assert dr.outcome == "error"
        assert dr.output is None
        assert dr.conclusion == (
            "Error: Child session failed to conclude. Complete message and tool contents "
            "for session child-x can be viewed with the history tool"
        )
        td.assert_awaited_once()
        dr.child_session_id = "child-x"
        result = _result(dr)
        assert result.is_error and result.first_text() == dr.conclusion
    finally:
        _clear()


async def test_child_stopped_before_concluding_is_interrupted_not_failed():
    from hypergolic.contrib.tools.child_session import _result

    _clear()
    try:
        future = asyncio.get_running_loop().create_future()
        _pending_dispatches["child-s"] = future
        with (
            patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value=None),
            patch("hypergolic.dispatch.lifecycle._teardown_for_auto_conclude") as teardown,
        ):
            await finish_child_turn(
                "child-s", "parent-1", _make_message("partial"), _noop_broadcast, stopped=True,
            )
        dr = future.result()
        assert dr.outcome == "interrupted"
        assert dr.conclusion == (
            "Child session child-s was stopped before it concluded. Complete message and "
            "tool contents can be viewed with the history tool"
        )
        teardown.assert_not_called()
        dr.child_session_id = "child-s"
        result = _result(dr)
        assert result.is_error and result.first_text() == dr.conclusion
    finally:
        _clear()


async def test_conducted_child_stays_live_with_its_final_text():
    _clear()
    try:
        future = asyncio.get_running_loop().create_future()
        _pending_dispatches["child-eval"] = future
        with (
            patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value="parent-1"),
            patch("hypergolic.dispatch.lifecycle._teardown_for_auto_conclude") as teardown,
        ):
            await finish_child_turn("child-eval", "parent-1", _make_message("Finished"), _noop_broadcast)
        dr = future.result()
        assert dr.outcome == "ended_turn"
        assert dr.conducted is True
        assert dr.conclusion == "Finished"
        teardown.assert_not_called()
    finally:
        _clear()


async def test_reminder_only_for_a_waiting_dispatched_child_without_a_conclusion():
    _clear()
    try:
        child = build_session(sid="c1", parent_id="p1")
        with patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value=None):
            assert await needs_conclude_reminder(child) is False
            _pending_dispatches["c1"] = asyncio.get_running_loop().create_future()
            assert await needs_conclude_reminder(child) is True
            assert await needs_conclude_reminder(child.model_copy(update={"conducted_by": "p1"})) is False
        with patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value="p1"):
            assert await needs_conclude_reminder(child) is False
        record_conclusion("c1", Conclusion("success", {"status": "success"}))
        with patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value=None):
            assert await needs_conclude_reminder(child) is False
    finally:
        _clear()


# ── fail_dispatch_if_child ──────────────────────────────────────────────────


def test_fail_dispatch_no_parent():
    _clear()
    assert fail_dispatch_if_child("orphan", "error", AsyncMock()) is False


async def test_fail_dispatch_with_parent_fails_the_call_then_ends_the_child():
    _clear()
    future = asyncio.get_running_loop().create_future()
    _pending_dispatches["child-fail"] = future
    _child_to_parent["child-fail"] = "parent-fail"
    broadcast = AsyncMock()
    try:
        with patch("hypergolic.dispatch.child_end.end_child", new_callable=AsyncMock) as end:
            result = fail_dispatch_if_child("child-fail", "DB crashed", broadcast)
            await asyncio.sleep(0)

        assert result is True
        dr = future.result()
        assert dr.outcome == "error"
        assert "DB crashed" in dr.conclusion
        # Same cleanup as `dispatch --conclude`, but the child keeps ERROR.
        end.assert_awaited_once_with("child-fail", broadcast, status=SessionStatus.ERROR)
    finally:
        _clear()


async def test_fail_dispatch_keeps_a_conducted_child_live():
    _clear()
    future = asyncio.get_running_loop().create_future()
    _pending_dispatches["child-eval"] = future
    _child_to_parent["child-eval"] = "parent-eval"
    try:
        with (
            patch("hypergolic.dispatch.lifecycle.load_conducted_by", return_value="parent-eval"),
            patch("hypergolic.dispatch.child_end.end_child", new_callable=AsyncMock) as end,
        ):
            assert fail_dispatch_if_child("child-eval", "HTTP 504", AsyncMock()) is True
            await asyncio.sleep(0)
        assert future.result().outcome == "error"
        end.assert_not_awaited()
    finally:
        _clear()


# ── cancel_child_dispatches ────────────────────────────────────────────────


def test_cancel_interrupts_children():
    _clear()
    loop = asyncio.new_event_loop()
    try:
        future = loop.create_future()
        _pending_dispatches["child-c"] = future
        _child_to_parent["child-c"] = "parent-c"

        with (
            patch("hypergolic.dispatch.lifecycle.set_session_status") as mock_status,
            patch("hypergolic.dispatch.lifecycle.schedule_session_sandbox_cleanup"),
            patch("hypergolic.dispatch.lifecycle._teardown_child_workspace", new_callable=AsyncMock),
        ):
            loop.run_until_complete(cancel_child_dispatches("parent-c"))

        dr = future.result()
        assert dr.outcome == "suppressed"
        assert "child-c" not in _pending_dispatches
        mock_status.assert_called_once_with("child-c", SessionStatus.INTERRUPTED)
    finally:
        loop.close()
        _clear()


def test_cancel_noop_when_no_children():
    _clear()
    asyncio.run(cancel_child_dispatches("parent-with-no-children"))  # must not raise


def test_cancel_swallows_teardown_errors():
    _clear()
    loop = asyncio.new_event_loop()
    try:
        future = loop.create_future()
        _pending_dispatches["child-err"] = future
        _child_to_parent["child-err"] = "parent-err"

        with (
            patch("hypergolic.dispatch.lifecycle.set_session_status"),
            patch("hypergolic.dispatch.lifecycle.schedule_session_sandbox_cleanup"),
            patch("hypergolic.dispatch.lifecycle._teardown_child_workspace", new_callable=AsyncMock, side_effect=RuntimeError("boom")),
        ):
            try:
                loop.run_until_complete(cancel_child_dispatches("parent-err"))
            except RuntimeError:
                pytest.fail("cancel_child_dispatches must not propagate teardown errors")

        assert future.result().outcome == "suppressed"
    finally:
        loop.close()
        _clear()
