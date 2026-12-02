import asyncio
import logging
import time
from typing import Any

from hypergolic.enums import SessionStatus
from hypergolic.messages.types import BroadcastFn
from hypergolic.sessions.status import approval_closed, approval_opened
from hypergolic.telemetry.events import emit
from hypergolic.tools import approval_audit, approval_delegate
from hypergolic.tools.handlers import (
    AnnotationItem,
    ApprovalRequest,
    ApprovalResponse,
)
from hypergolic.websocket.hub import ConnectionHub
from hypergolic.websocket.schemas import (
    ApprovalDisplayedMessage,
    ApprovalResponseMessage,
)
from hypergolic.websocket.turn_manager import TurnManager

logger = logging.getLogger(__name__)


def build_approval_callback(
    hub: ConnectionHub,
    tm: TurnManager,
    broadcast: BroadcastFn,
):
    """Return an async approval_callback fanning out via the hub.

    The request payload is kept in ``tm.approval_payloads`` until resolved so
    a reconnecting client gets the approval card re-sent (see the router).
    A ``delegated`` request goes to the child's parent first (see
    :mod:`hypergolic.tools.approval_delegate`); the parent may hand it back
    to the human.

    Every card ends with a ``tool_approval_closed`` broadcast, answered or not,
    so a browser never keeps (or loses) a card on its own guess about the turn:
    a broker approval outlives the turn that started it.
    """

    async def approval_callback(req: ApprovalRequest) -> ApprovalResponse:
        if req.delegated:
            return await approval_delegate.ask(req, ask_human)
        return await ask_human(req)

    async def ask_human(req: ApprovalRequest) -> ApprovalResponse:
        payload: dict[str, Any] = {
            "type": "tool_approval_request",
            "tool_use_id": req.request_id,
            "tool_name": req.tool_name,
            "tool_display_name": req.tool_display_name or req.tool_name,
            "tool_input": req.tool_input,
            "session_id": req.session_id,
        }
        if req.approval_view is not None:
            payload["approval_view"] = req.approval_view.to_dict()

        loop = asyncio.get_running_loop()
        future: asyncio.Future[ApprovalResponse] = loop.create_future()
        tm.pending_approvals[req.request_id] = (req.session_id or "", future)
        tm.approval_payloads[req.request_id] = payload
        tm.approval_meta[req.request_id] = (req.session_id, req.tool_name, time.monotonic())
        if req.question is not None:
            payload["question"] = req.question
        waiting = SessionStatus.AWAITING_INPUT if req.question else SessionStatus.AWAITING_APPROVAL
        if req.session_id:
            await approval_opened(req.session_id, broadcast, waiting)
        sockets = await hub.send(payload)
        await approval_audit.record(
            "requested", request_id=req.request_id, session_id=req.session_id,
            tool=req.tool_name, delegated=req.delegated, sockets=sockets,
        )
        if sockets == 0:
            logger.warning(
                "Approval %s (%s) for session %s reached no browser; it is re-sent on reconnect",
                req.request_id, req.tool_name, req.session_id,
            )
        started = time.monotonic()

        outcome = "cancelled"
        try:
            response = await future
            outcome = "answered" if req.question else "approved" if response.approved else "denied"
            await approval_audit.record(
                "replied", request_id=req.request_id, session_id=req.session_id,
                tool=req.tool_name, approved=response.approved,
                wait_s=round(time.monotonic() - started, 1),
                reason=bool(response.denial_reason),
                annotations=len(response.annotations or []),
            )
            return response
        finally:
            tm.pending_approvals.pop(req.request_id, None)
            tm.approval_payloads.pop(req.request_id, None)
            tm.approval_meta.pop(req.request_id, None)
            await asyncio.shield(_close(req, outcome, round(time.monotonic() - started, 1), waiting))

    async def _close(req: ApprovalRequest, outcome: str, open_s: float, waiting: SessionStatus) -> None:
        try:
            await hub.send({
                "type": "tool_approval_closed",
                "tool_use_id": req.request_id,
                "session_id": req.session_id,
                "outcome": outcome,
            })
            await approval_audit.record(
                "closed", request_id=req.request_id, session_id=req.session_id,
                tool=req.tool_name, outcome=outcome, open_s=open_s,
            )
            if req.session_id:
                await approval_closed(req.session_id, broadcast, waiting)
        except Exception:
            logger.warning("Failed to close approval %s", req.request_id, exc_info=True)

    return approval_callback


async def record_approval_displayed(msg: ApprovalDisplayedMessage, tm: TurnManager) -> None:
    """Audit that a browser put the card on screen (once per surface per connection)."""
    meta = tm.approval_meta.get(msg.tool_use_id)
    session_id, tool, opened = meta if meta else (msg.session_id, None, None)
    await approval_audit.record(
        "displayed", request_id=msg.tool_use_id, session_id=session_id, tool=tool,
        surface=msg.surface, pending=meta is not None,
        after_s=round(time.monotonic() - opened, 1) if opened is not None else None,
    )


def resolve_approval_response(
    msg: ApprovalResponseMessage,
    tm: TurnManager,
) -> None:
    """Resolve a pending approval future from a client message."""
    entry = tm.pending_approvals.get(msg.tool_use_id)
    if not entry:
        logger.warning(
            "Dropping approval response for unknown request %s "
            "(approved=%s, %d annotations) — the pending request is gone, "
            "likely resolved already or lost to a server restart",
            msg.tool_use_id, msg.approved, len(msg.annotations or []),
        )
        emit(
            "approval.reply_dropped", request_id=msg.tool_use_id, approved=msg.approved,
        )
        return
    _sid, future = entry
    if future.done():
        return
    annotations = None
    if msg.annotations:
        annotations = [
            AnnotationItem(
                highlighted_text=a.highlighted_text,
                comment=a.comment,
            )
            for a in msg.annotations
        ]
    future.set_result(ApprovalResponse(
        approved=msg.approved,
        denial_reason=msg.denial_reason,
        annotations=annotations,
        answer=msg.answer,
    ))
