from __future__ import annotations

import logging
from collections.abc import Sequence

from hypergolic.db.models import DBSessionEvent
from hypergolic.enums import SessionStatus
from hypergolic.harness.primitives.watcher import (
    DeliveryContext,
    DeliveryDecision,
    Watcher,
)
from hypergolic.messages import message_rows
from hypergolic.messages.turn_compaction import compaction_lock
from hypergolic.messages.types import BroadcastEvent
from hypergolic.watchers import event_rows
from hypergolic.watchers.broadcasts import broadcast_events_updated
from hypergolic.watchers.formatting import build_event_message
from hypergolic.websocket.helpers import serialize_event
from hypergolic.websocket.hub import get_hub

logger = logging.getLogger(__name__)


def evaluate_delivery(
    watcher: Watcher,
    ctx: DeliveryContext,
    *,
    session_status: SessionStatus = SessionStatus.IDLE,
    session_origin: str | None = None,
) -> DeliveryDecision:
    try:
        decision = watcher.delivery_policy(ctx)
    except Exception:
        logger.warning(
            "Delivery policy for watcher '%s' raised; defaulting to 'stage'",
            watcher.id, exc_info=True,
        )
        return "stage"
    if decision == "wake":
        if session_status == SessionStatus.ERROR or session_origin == "cli":
            return "stage"
        if ctx.consecutive_auto_turns >= watcher.max_auto_turns:
            logger.info(
                "Watcher '%s' on session %s reached max_auto_turns=%d; staging event",
                watcher.id, ctx.session.id, watcher.max_auto_turns,
            )
            return "stage"
    return decision


async def deliver_to_transcript(session_id: str, rows: Sequence[DBSessionEvent]) -> None:
    messages = [build_event_message(r) for r in rows]
    async with compaction_lock(session_id):
        await message_rows.ainsert(*messages)
        await event_rows.aupdate_status(
            session_id, to_status="delivered", event_ids=[r.id for r in rows],
        )
    hub = get_hub()
    for msg in messages:
        await hub.send(serialize_event(BroadcastEvent(
            type="event_message",
            role="event",
            content=msg.content,
            session_id=session_id,
            message_id=msg.id,
        )))
    await broadcast_events_updated(session_id)
