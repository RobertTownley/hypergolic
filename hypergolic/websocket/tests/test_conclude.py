import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.websocket.conclude import handle_conclude_session
from hypergolic.websocket.schemas import ConcludeSessionMessage
from hypergolic.websocket.turn_manager import TurnManager
from tests.conftest import make_session


@pytest.fixture(autouse=True)
def _sandbox_running():
    with patch(
        "hypergolic.dispatch.conclude.worktree.session_container",
        AsyncMock(return_value="ws-container"),
    ):
        yield


def _make_msg(
    session_id="s-1",
    rating=4,
    feedback="good",
    delete_worktree=True,
    delete_branch=True,
    analyze_learnings=False,
):
    return ConcludeSessionMessage(
        session_id=session_id,
        rating=rating,
        feedback=feedback,
        delete_worktree=delete_worktree,
        delete_branch=delete_branch,
        analyze_learnings=analyze_learnings,
    )


@patch("hypergolic.websocket.conclude.cancel_child_dispatches")
async def test_conclude_basic(mock_cancel, broadcast, session_rows):
    ws = AsyncMock()
    tm = TurnManager()
    row = session_rows[make_session(sid="s-1")]

    msg = _make_msg()
    await handle_conclude_session(msg, ws, tm, broadcast)

    mock_cancel.assert_called_once_with("s-1")
    broadcast.assert_called_once()
    event = broadcast.call_args[0][0]
    assert event.type == "session_status_change"

    ws.send_json.assert_called_once()
    sent = ws.send_json.call_args[0][0]
    assert sent["type"] == "session_concluded"
    assert sent["conclusion_rating"] == 4
    assert sent["conclusion_feedback"] == "good"
    assert (row.status, row.conclusion_rating, row.conclusion_feedback) == ("concluded", 4, "good")
    assert row.concluded_at is not None


@patch("hypergolic.websocket.conclude.cancel_child_dispatches")
async def test_conclude_is_a_noop_while_already_concluding(mock_cancel, broadcast):
    make_session(sid="s-1", status="concluding")
    ws = AsyncMock()
    await handle_conclude_session(_make_msg(), ws, TurnManager(), broadcast)
    mock_cancel.assert_not_called()
    ws.send_json.assert_not_called()


@patch("hypergolic.websocket.conclude.end_children", new_callable=AsyncMock)
@patch("hypergolic.websocket.conclude.cancel_child_dispatches")
async def test_conclude_ends_children_through_child_end(mock_cancel, mock_end, broadcast):
    ws = AsyncMock()
    tm = TurnManager()
    await handle_conclude_session(_make_msg(), ws, tm, broadcast)

    mock_end.assert_awaited_once_with("s-1", broadcast, tm.cancel_existing_turn)


@pytest.mark.timeout(2)
@patch("hypergolic.websocket.conclude.cancel_child_dispatches")
async def test_conclude_cancels_active_turn(mock_cancel, broadcast, monkeypatch):
    monkeypatch.setattr("hypergolic.websocket.turn_manager.CANCEL_GRACE", 0.01)
    ws = AsyncMock()
    tm = TurnManager()

    async def long_coro(cancel_event: asyncio.Event) -> None:
        await asyncio.sleep(10)

    tm.start_turn("s-1", long_coro)

    msg = _make_msg()
    await handle_conclude_session(msg, ws, tm, broadcast)

    assert "s-1" not in tm.session_tasks or tm.session_tasks["s-1"].done()


@patch("hypergolic.websocket.conclude.schedule_session_sandbox_cleanup")
@patch("hypergolic.websocket.conclude.cancel_child_dispatches")
async def test_conclude_schedules_sandbox_cleanup(mock_cancel, mock_sched, broadcast):
    await handle_conclude_session(_make_msg(), AsyncMock(), TurnManager(), broadcast)

    mock_sched.assert_called_once_with("s-1")


@patch("hypergolic.websocket.conclude.schedule_session_sandbox_cleanup")
@patch("hypergolic.websocket.conclude.maybe_dispatch_distillation", new_callable=AsyncMock)
@patch("hypergolic.websocket.conclude.should_distill", new_callable=AsyncMock, return_value=True)
@patch("hypergolic.websocket.conclude.cancel_child_dispatches")
async def test_distilling_conclude_defers_sandbox_cleanup(
    mock_cancel, mock_should, mock_distill, mock_sched, broadcast,
):
    make_session(sid="s-1")
    with patch("hypergolic.websocket.conclude.teardown_worktree_at_conclude", new_callable=AsyncMock):
        await handle_conclude_session(_make_msg(analyze_learnings=True), AsyncMock(), TurnManager(), broadcast)

    mock_sched.assert_not_called()
    await asyncio.sleep(0)
    mock_distill.assert_awaited_once()
