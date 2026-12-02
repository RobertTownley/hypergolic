import asyncio
import json
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from anthropic.types import Message, TextBlock, Usage

from hypergolic.contrib.tools.child_session import _result
from hypergolic.dispatch.lifecycle import (
    _extract_final_text,
    auto_conclude_if_needed,
    cancel_child_dispatches,
    fail_dispatch_if_child,
)
from hypergolic.dispatch.state import (
    DispatchResult,
    _child_to_parent,
    _finalize_on_auto_conclude,
    _pending_dispatches,
)
from hypergolic.enums import SessionStatus
from hypergolic.output import CHAT_OUTPUT, EDITOR_OUTPUT, TASK_OUTPUT
from tests.helpers.blocks import first_text

LIFECYCLE = "hypergolic.dispatch.lifecycle"


def _clear_dispatch_state():
    _pending_dispatches.clear()
    _child_to_parent.clear()
    _finalize_on_auto_conclude.clear()


@pytest.fixture(autouse=True)
def _dispatch_state():
    _clear_dispatch_state()
    yield
    _clear_dispatch_state()


@pytest.fixture
def effects():
    with ExitStack() as stack:
        def stub(name, **kwargs):
            return stack.enter_context(patch(f"{LIFECYCLE}.{name}", **kwargs))

        yield SimpleNamespace(
            load_session=stub("load_session", return_value=None),
            load_conducted_by=stub("load_conducted_by", return_value=None),
            role_output_format=stub("role_output_format"),
            teardown=stub("_teardown_for_auto_conclude", new=AsyncMock(return_value="branch-x")),
            set_status=stub("set_session_status_and_broadcast", new=AsyncMock()),
            set_concluded_at=stub("set_concluded_at"),
            sandbox_cleanup=stub("schedule_session_sandbox_cleanup"),
            release_snapshots=stub("release_harness_snapshots"),
        )


def _message(*texts: str) -> Message:
    return Message(
        id="msg-1",
        type="message",
        role="assistant",
        content=[TextBlock(type="text", text=text) for text in texts],
        model="claude-3-5-sonnet-20241022",
        stop_reason="end_turn",
        stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )


def _pending(child_id: str, parent_id: str | None = None) -> asyncio.Future[DispatchResult]:
    future = asyncio.get_running_loop().create_future()
    _pending_dispatches[child_id] = future
    if parent_id:
        _child_to_parent[child_id] = parent_id
    return future


async def _end_turn(effects, child_id, output_format, payload) -> DispatchResult:
    effects.load_session.return_value = MagicMock()
    effects.role_output_format.return_value = output_format
    future = _pending(child_id)
    await auto_conclude_if_needed(child_id, "parent-1", _message(json.dumps(payload)), AsyncMock())
    return future.result()


def test_final_text_joins_text_blocks():
    assert _extract_final_text(_message("A", "B")) == "A\nB"


def test_final_text_placeholder_without_text():
    assert _extract_final_text(_message()) == "<no text content>"


async def test_auto_conclude_skips_an_already_resolved_dispatch(effects):
    _pending("done-child").set_result(DispatchResult(outcome="success", conclusion="done"))
    _finalize_on_auto_conclude.add("done-child")

    assert await auto_conclude_if_needed("done-child", "parent", _message("hi"), AsyncMock()) is False

    effects.teardown.assert_not_called()


async def test_auto_conclude_send_turn_child_stays_live(effects):
    future = _pending("child-3")

    assert await auto_conclude_if_needed("child-3", "parent-1", _message("the final message"), AsyncMock())

    dr = future.result()
    assert dr.outcome == "ended_turn"
    assert "child-3" in dr.conclusion
    assert "the final message" in dr.conclusion
    assert dr.auto_concluded is True
    assert dr.reply_text == "the final message"
    assert dr.worktree_branch is None
    effects.set_status.assert_not_called()
    effects.teardown.assert_not_called()


async def test_auto_conclude_dispatch_child_is_finalized(effects):
    future = _pending("child-4")
    _finalize_on_auto_conclude.add("child-4")
    broadcast = AsyncMock()

    assert await auto_conclude_if_needed("child-4", "parent-1", _message("done here"), broadcast)

    dr = future.result()
    assert dr.auto_concluded is True
    assert dr.worktree_branch == "branch-x"
    effects.teardown.assert_awaited_once_with("child-4", broadcast)
    effects.set_status.assert_awaited_once_with("child-4", SessionStatus.CONCLUDED, broadcast)
    effects.set_concluded_at.assert_called_once_with("child-4")
    effects.sandbox_cleanup.assert_called_once_with("child-4")
    effects.release_snapshots.assert_called_once_with("child-4")
    assert [call.args[0].type for call in broadcast.await_args_list] == ["dispatch_concluded"]
    assert "child-4" not in _finalize_on_auto_conclude


async def test_terminal_outcome_finalizes_child(effects):
    payload = {"outcome": "done", "summary": "Shipped shortcuts", "files": ["a.tsx"]}

    dr = await _end_turn(effects, "child-done", TASK_OUTPUT, payload)

    assert dr.outcome == "success"
    assert dr.auto_concluded is False
    assert dr.output == payload
    assert "Shipped shortcuts" in dr.conclusion
    assert dr.worktree_branch == "branch-x"
    effects.set_status.assert_awaited_once()


async def test_failed_outcome_reports_failure(effects):
    dr = await _end_turn(effects, "child-fail", TASK_OUTPUT, {"outcome": "failed", "reason": "Spec missing"})

    assert dr.outcome == "failure"
    assert "Spec missing" in dr.conclusion


async def test_non_terminal_outcome_keeps_child_live(effects):
    payload = {"outcome": "needs_input", "question": "Where does this copy appear?"}

    dr = await _end_turn(effects, "child-ask", EDITOR_OUTPUT, payload)

    assert dr.outcome == "ended_turn"
    assert dr.output == payload
    effects.teardown.assert_not_called()
    effects.set_status.assert_not_called()
    dr.child_session_id = "child-ask"
    text = first_text(_result(dr).content)
    assert "paused with outcome `needs_input`" in text
    assert "Where does this copy appear?" in text
    assert '{"outcome"' not in text


async def test_conducted_child_stays_live_on_terminal_outcome(effects):
    effects.load_conducted_by.return_value = "parent-1"

    dr = await _end_turn(effects, "child-eval", CHAT_OUTPUT, {"outcome": "done", "summary": "Finished"})

    assert dr.outcome == "ended_turn"
    assert dr.conducted is True
    effects.teardown.assert_not_called()


@pytest.mark.parametrize("conducted_by", [None, "parent-fail"], ids=["dispatched", "conducted"])
async def test_fail_dispatch_ends_the_child_unless_conducted(conducted_by):
    future = _pending("child-fail", "parent-fail")
    broadcast = AsyncMock()

    with (
        patch(f"{LIFECYCLE}.load_conducted_by", return_value=conducted_by),
        patch("hypergolic.dispatch.child_end.end_child", new_callable=AsyncMock) as end,
    ):
        assert fail_dispatch_if_child("child-fail", "DB crashed", broadcast) is True
        await asyncio.sleep(0)

    dr = future.result()
    assert dr.outcome == "failure"
    assert "DB crashed" in dr.conclusion
    if conducted_by:
        end.assert_not_awaited()
    else:
        end.assert_awaited_once_with("child-fail", broadcast, status=SessionStatus.ERROR)


@pytest.mark.parametrize("teardown_error", [None, RuntimeError("boom")], ids=["teardown ok", "teardown fails"])
async def test_cancel_interrupts_children(teardown_error):
    future = _pending("child-c", "parent-c")

    with (
        patch(f"{LIFECYCLE}.set_session_status") as set_status,
        patch(f"{LIFECYCLE}.schedule_session_sandbox_cleanup") as sandbox_cleanup,
        patch(f"{LIFECYCLE}._teardown_child_worktree", new=AsyncMock(side_effect=teardown_error)),
    ):
        await cancel_child_dispatches("parent-c")

    assert future.result().outcome == "suppressed"
    assert "child-c" not in _pending_dispatches
    set_status.assert_called_once_with("child-c", SessionStatus.INTERRUPTED)
    sandbox_cleanup.assert_called_once_with("child-c")
