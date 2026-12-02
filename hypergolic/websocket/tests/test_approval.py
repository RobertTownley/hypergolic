import asyncio
from unittest.mock import AsyncMock

import pytest

from hypergolic.db.models import DBApprovalEvent, DBSession
from hypergolic.enums import SessionStatus
from hypergolic.sessions.status import set_session_status_and_broadcast
from hypergolic.tools.approval_view import ResolvedView
from hypergolic.tools.handlers import ApprovalRequest, ApprovalResponse
from hypergolic.websocket.approval import (
    build_approval_callback,
    record_approval_displayed,
    resolve_approval_response,
)
from hypergolic.websocket.schemas import (
    AnnotationPayload,
    ApprovalDisplayedMessage,
    ApprovalResponseMessage,
)
from hypergolic.websocket.turn_manager import PendingApproval, TurnManager


async def test_approval_callback_basic(broadcast):
    hub = AsyncMock()
    tm = TurnManager()

    callback = build_approval_callback(hub, tm, broadcast)

    req = ApprovalRequest(
        request_id="tu-1",
        tool_name="write_file",
        tool_input={"path": "/tmp/x"},
        session_id="s-1",
    )

    async def approve_soon():
        await asyncio.sleep(0.01)
        tm.pending_approvals["tu-1"].future.set_result(ApprovalResponse(approved=True))

    task = asyncio.create_task(approve_soon())
    result = await callback(req)
    await task

    assert result.approved is True
    request, closed = (c.args[0] for c in hub.send.call_args_list)
    assert request["type"] == "tool_approval_request"
    assert request["tool_use_id"] == "tu-1"
    assert closed == {
        "type": "tool_approval_closed", "tool_use_id": "tu-1",
        "session_id": "s-1", "outcome": "approved",
    }
    assert broadcast.call_count == 2  # AWAITING_APPROVAL + TOOL_USE


async def test_approval_callback_no_session_id(broadcast):
    hub = AsyncMock()
    tm = TurnManager()

    callback = build_approval_callback(hub, tm, broadcast)

    req = ApprovalRequest(
        request_id="tu-2",
        tool_name="cmd",
        tool_input={},
        session_id=None,
    )

    async def approve_soon():
        await asyncio.sleep(0.01)
        fut = tm.pending_approvals["tu-2"].future
        fut.set_result(ApprovalResponse(approved=False, denial_reason="no"))

    task = asyncio.create_task(approve_soon())
    result = await callback(req)
    await task

    assert result.approved is False
    broadcast.assert_not_called()


async def test_approval_callback_with_approval_view(broadcast):
    hub = AsyncMock()
    tm = TurnManager()

    callback = build_approval_callback(hub, tm, broadcast)

    view = ResolvedView(blocks=[{
        "type": "code",
        "value": "ls",
        "language": "bash",
        "label": None,
        "max_height": "half",
    }])
    req = ApprovalRequest(
        request_id="tu-3",
        tool_name="cmd",
        tool_input={"command": "ls"},
        session_id="s-1",
        approval_view=view,
        tool_display_name="Shell Command",
    )

    async def approve_soon():
        await asyncio.sleep(0.01)
        fut = tm.pending_approvals["tu-3"].future
        fut.set_result(ApprovalResponse(approved=True))

    task = asyncio.create_task(approve_soon())
    result = await callback(req)
    await task

    payload = hub.send.call_args_list[0].args[0]
    assert payload["tool_display_name"] == "Shell Command"
    assert "approval_view" in payload
    assert payload["approval_view"]["blocks"][0]["value"] == "ls"
    assert payload["approval_view"]["show_raw_json"] is True
    assert result.approved is True


async def test_approval_callback_cleans_up_on_cancel(broadcast):
    hub = AsyncMock()
    tm = TurnManager()

    callback = build_approval_callback(hub, tm, broadcast)

    req = ApprovalRequest(
        request_id="tu-4",
        tool_name="cmd",
        tool_input={},
        session_id="s-1",
    )

    async def cancel_soon():
        await asyncio.sleep(0.01)
        fut = tm.pending_approvals["tu-4"].future
        fut.cancel()

    task = asyncio.create_task(cancel_soon())
    with pytest.raises(asyncio.CancelledError):
        await callback(req)
    await task
    assert "tu-4" not in tm.pending_approvals
    closed = hub.send.call_args_list[-1].args[0]
    assert closed["type"] == "tool_approval_closed"
    assert closed["outcome"] == "cancelled"


async def test_approval_trail_is_persisted(broadcast, audit_rows):
    hub = AsyncMock()
    hub.send.return_value = 0
    tm = TurnManager()
    callback = build_approval_callback(hub, tm, broadcast)
    req = ApprovalRequest(request_id="tu-5", tool_name="land", tool_input={}, session_id="s-1")

    async def display_then_approve():
        await asyncio.sleep(0.01)
        await record_approval_displayed(
            ApprovalDisplayedMessage(tool_use_id="tu-5", surface="merge_review"), tm,
        )
        fut = tm.pending_approvals["tu-5"].future
        fut.set_result(ApprovalResponse(approved=True))

    task = asyncio.create_task(display_then_approve())
    await callback(req)
    await task

    rows = audit_rows.of(DBApprovalEvent)
    assert [r.kind for r in rows] == ["requested", "displayed", "replied", "closed"]
    assert {r.request_id for r in rows} == {"tu-5"}
    assert rows[0].detail["sockets"] == 0
    assert rows[1].detail["surface"] == "merge_review"
    assert rows[1].tool_name == "land"
    assert rows[3].detail["outcome"] == "approved"


async def test_card_raised_after_turn_restores_idle(broadcast, session_rows):
    session_rows.insert(DBSession(
        id="s-7", project_id="p", model="opus", status=SessionStatus.IDLE,
    ))
    hub = AsyncMock()
    tm = TurnManager()
    callback = build_approval_callback(hub, tm, broadcast)
    req = ApprovalRequest(request_id="tu-7", tool_name="land", tool_input={}, session_id="s-7")

    task = asyncio.create_task(callback(req))
    await asyncio.sleep(0.01)
    assert session_rows["s-7"].status == SessionStatus.AWAITING_APPROVAL
    fut = tm.pending_approvals["tu-7"].future
    fut.set_result(ApprovalResponse(approved=True))
    await task
    assert session_rows["s-7"].status == SessionStatus.IDLE


async def test_status_stays_awaiting_while_turn_moves_on(broadcast, session_rows):
    """A broker approval outlives its turn: IDLE must not hide the open card."""
    hub = AsyncMock()
    tm = TurnManager()
    callback = build_approval_callback(hub, tm, broadcast)
    req = ApprovalRequest(request_id="tu-6", tool_name="land", tool_input={}, session_id="s-1")

    task = asyncio.create_task(callback(req))
    await asyncio.sleep(0.01)
    await set_session_status_and_broadcast("s-1", SessionStatus.IDLE, broadcast)
    shown = [c.args[0].content[0]["status"] for c in broadcast.call_args_list]
    assert shown == ["awaiting_approval", "awaiting_approval"]

    fut = tm.pending_approvals["tu-6"].future
    fut.set_result(ApprovalResponse(approved=True))
    await task
    assert broadcast.call_args_list[-1].args[0].content[0]["status"] == "idle"


def test_resolve_approval_response_approved():
    tm = TurnManager()
    loop = asyncio.new_event_loop()
    fut = loop.create_future()
    tm.pending_approvals["tu-1"] = PendingApproval(session_id="s-1", tool_name="t", payload={}, future=fut, opened_at=0.0)

    msg = ApprovalResponseMessage(
        tool_use_id="tu-1",
        approved=True,
    )
    resolve_approval_response(msg, tm)
    assert fut.done()
    assert fut.result().approved is True
    loop.close()


def test_resolve_approval_response_denied_with_annotations():
    tm = TurnManager()
    loop = asyncio.new_event_loop()
    fut = loop.create_future()
    tm.pending_approvals["tu-2"] = PendingApproval(session_id="s-1", tool_name="t", payload={}, future=fut, opened_at=0.0)

    msg = ApprovalResponseMessage(
        tool_use_id="tu-2",
        approved=False,
        denial_reason="bad code",
        annotations=[AnnotationPayload(highlighted_text="line 5", comment="fix this")],
    )
    resolve_approval_response(msg, tm)
    result = fut.result()
    assert result.approved is False
    assert result.denial_reason == "bad code"
    assert len(result.annotations) == 1
    assert result.annotations[0].highlighted_text == "line 5"
    loop.close()


def test_resolve_approval_response_no_pending():
    tm = TurnManager()
    msg = ApprovalResponseMessage(tool_use_id="tu-999", approved=True)
    resolve_approval_response(msg, tm)


def test_resolve_approval_response_already_done():
    tm = TurnManager()
    loop = asyncio.new_event_loop()
    fut = loop.create_future()
    fut.set_result(ApprovalResponse(approved=True))
    tm.pending_approvals["tu-1"] = PendingApproval(session_id="s-1", tool_name="t", payload={}, future=fut, opened_at=0.0)

    msg = ApprovalResponseMessage(tool_use_id="tu-1", approved=False)
    resolve_approval_response(msg, tm)
    assert fut.result().approved is True
    loop.close()


async def test_question_shows_awaiting_input_and_returns_the_answer(broadcast, session_rows):
    session_rows.insert(DBSession(
        id="s-q", project_id="p", model="opus", status=SessionStatus.TOOL_USE,
    ))
    hub = AsyncMock()
    tm = TurnManager()
    callback = build_approval_callback(hub, tm, broadcast)
    req = ApprovalRequest(
        request_id="q-1", tool_name="ask_user", tool_input={}, session_id="s-q",
        question={"text": "Which?", "options": ["A"]},
    )

    task = asyncio.create_task(callback(req))
    await asyncio.sleep(0.01)
    assert session_rows["s-q"].status == SessionStatus.AWAITING_INPUT
    assert tm.pending_approvals["q-1"].payload["question"] == {"text": "Which?", "options": ["A"]}
    resolve_approval_response(
        ApprovalResponseMessage(tool_use_id="q-1", approved=True, answer="A"), tm,
    )
    response = await task
    assert response.answer == "A"
    assert session_rows["s-q"].status == SessionStatus.TOOL_USE
    closed = hub.send.call_args_list[-1].args[0]
    assert closed["outcome"] == "answered"


async def test_an_approval_outranks_an_open_question(broadcast, session_rows):
    session_rows.insert(DBSession(
        id="s-r", project_id="p", model="opus", status=SessionStatus.TOOL_USE,
    ))
    tm = TurnManager()
    callback = build_approval_callback(AsyncMock(), tm, broadcast)
    question = ApprovalRequest(
        request_id="q-2", tool_name="ask_user", tool_input={}, session_id="s-r",
        question={"text": "Which?", "options": []},
    )
    approval = ApprovalRequest(request_id="a-2", tool_name="land", tool_input={}, session_id="s-r")

    asking = asyncio.create_task(callback(question))
    await asyncio.sleep(0.01)
    gating = asyncio.create_task(callback(approval))
    await asyncio.sleep(0.01)
    assert session_rows["s-r"].status == SessionStatus.AWAITING_APPROVAL

    tm.pending_approvals["a-2"].future.set_result(ApprovalResponse(approved=True))
    await gating
    assert session_rows["s-r"].status == SessionStatus.AWAITING_INPUT

    tm.pending_approvals["q-2"].future.set_result(ApprovalResponse(approved=True, answer="x"))
    await asking
    assert session_rows["s-r"].status == SessionStatus.TOOL_USE
