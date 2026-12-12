from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Sequence

import hypergolic.dispatch.state as dispatch_state
from hypergolic.db.models import DBSessionEvent, DBSessionWatch
from hypergolic.enums import SessionStatus
from hypergolic.harness.app.state import app_context, get_app
from hypergolic.harness.primitives.bundles import resolve_prompt
from hypergolic.harness.primitives.watcher import (
    DeliveryContext,
    Watcher,
    WatchEvent,
)
from hypergolic.ids import new_id
from hypergolic.pins.restore import session_app
from hypergolic.sessions import session_rows
from hypergolic.sessions.operations import load_session
from hypergolic.sessions.status import has_open_cards, session_ended
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.watchers.broadcasts import broadcast_events_updated
from hypergolic.watchers.delivery import deliver_to_transcript, evaluate_delivery
from hypergolic.websocket.turn_manager import get_turn_manager

logger = logging.getLogger(__name__)

_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
_drain_tasks: set[asyncio.Task[None]] = set()
_MANUAL_WAKE_STATUSES = {SessionStatus.IDLE, SessionStatus.ERROR}


async def reset_auto_turns(session_id: str) -> None:
    await session_rows.aupdate(session_id, consecutive_auto_turns=0)


async def ingest_watch_events(
    watch_row: DBSessionWatch,
    watcher: Watcher,
    events: Sequence[WatchEvent],
) -> None:
    if not events:
        return
    session_id = watch_row.session_id
    if await session_ended(session_id):
        await watch_rows.acancel_matching(session_id, watch_id=watch_row.id)
        return
    app = (await session_app(session_id)) or get_app()
    db_sess = await session_rows.afetch(session_id)
    if db_sess is None:
        return
    with app_context(app):
        session = await asyncio.to_thread(load_session, session_id)
        prompt_text = resolve_prompt(watcher, app)
        to_insert: list[DBSessionEvent] = []
        status = SessionStatus(db_sess.status)
        for ev in events:
            dctx = DeliveryContext(event=ev, session=session, consecutive_auto_turns=db_sess.consecutive_auto_turns)
            decision = evaluate_delivery(
                watcher, dctx, session_status=status, session_origin=db_sess.origin,
            )
            if decision == "drop":
                continue
            to_insert.append(DBSessionEvent(
                id=new_id(), session_id=session_id, watch_id=watch_row.id,
                watcher_id=watcher.id, watcher_name=watcher.name, watch_key=watch_row.watch_key,
                kind=ev.kind, title=ev.title, body=ev.body,
                data=dict(ev.data) if ev.data is not None else None,
                prompt=prompt_text, status="queued" if decision == "wake" else "staged",
            ))
    if not to_insert:
        return
    await event_rows.ainsert(*to_insert)
    await broadcast_events_updated(session_id)
    await maybe_drain_inbox(session_id)


async def _can_wake(session_id: str, *, allow_error: bool = False) -> bool:
    if dispatch_state._turn_runner is None:
        return False
    if has_open_cards(session_id) or get_turn_manager().has_active_turn(session_id):
        return False
    row = await session_rows.afetch(session_id)
    if row is None or row.concluded_at is not None:
        return False
    if not allow_error and (row.resume_pending or row.origin == "cli"):
        return False
    allowed = _MANUAL_WAKE_STATUSES if allow_error else {SessionStatus.IDLE}
    return SessionStatus(row.status) in allowed


async def maybe_drain_inbox(session_id: str) -> bool:
    async with _locks[session_id]:
        queued = await event_rows.afor_session(session_id, statuses=("queued",))
        if not queued or not await _can_wake(session_id):
            return False
        runner = dispatch_state._turn_runner
        if runner is None:
            return False
        pending = await event_rows.afor_session(session_id, statuses=("staged", "queued"))
        db_sess = await session_rows.afetch(session_id)
        next_auto = (db_sess.consecutive_auto_turns if db_sess else 0) + 1
        await session_rows.aupdate(session_id, consecutive_auto_turns=next_auto)
        await deliver_to_transcript(session_id, pending)
        runner(session_id, None)
        return True


def schedule_inbox_drain(session_id: str) -> None:
    async def _run() -> None:
        await asyncio.sleep(0)
        try:
            await maybe_drain_inbox(session_id)
        except Exception:
            logger.warning("Failed to drain event inbox for session %s", session_id, exc_info=True)

    task = asyncio.create_task(_run())
    _drain_tasks.add(task)
    task.add_done_callback(_drain_tasks.discard)


async def stage_queued_events(session_id: str) -> int:
    async with _locks[session_id]:
        count = await event_rows.aupdate_status(
            session_id, to_status="staged", from_statuses=("queued",),
        )
    if count > 0:
        await broadcast_events_updated(session_id)
    return count


async def reconcile_queued_events() -> None:
    for session_id in await event_rows.aqueued_session_ids():
        if await session_ended(session_id):
            await event_rows.aupdate_status(
                session_id, to_status="dismissed", from_statuses=("queued",),
            )
            continue
        if await maybe_drain_inbox(session_id):
            continue
        row = await session_rows.afetch(session_id)
        if (
            (row is None or not row.resume_pending)
            and not has_open_cards(session_id)
            and not get_turn_manager().has_active_turn(session_id)
        ):
            await stage_queued_events(session_id)


async def flush_pending_for_user_turn(session_id: str) -> None:
    await session_rows.aupdate(session_id, consecutive_auto_turns=0, resume_pending=False)
    async with _locks[session_id]:
        pending = await event_rows.afor_session(session_id, statuses=("staged", "queued"))
        if pending:
            await deliver_to_transcript(session_id, pending)


async def wake_staged_events(
    session_id: str, event_ids: Sequence[str] | None = None,
) -> int:
    id_filter = set(event_ids) if event_ids is not None else None
    async with _locks[session_id]:
        pending = await event_rows.afor_session(session_id, statuses=("staged", "queued"))
        targets = [r for r in pending if id_filter is None or r.id in id_filter]
        if not targets:
            return 0
        if await _can_wake(session_id, allow_error=True):
            runner = dispatch_state._turn_runner
            assert runner is not None
            await session_rows.aupdate(session_id, consecutive_auto_turns=1, resume_pending=False)
            await deliver_to_transcript(session_id, targets)
            runner(session_id, None)
            return len(targets)
        if has_open_cards(session_id) or get_turn_manager().has_active_turn(session_id):
            await session_rows.aupdate(session_id, consecutive_auto_turns=0)
            count = await event_rows.aupdate_status(
                session_id, to_status="queued", from_statuses=("staged",),
                event_ids=[r.id for r in targets],
            )
            if count > 0:
                await broadcast_events_updated(session_id)
            return len(targets)
        return 0


async def dismiss_events(
    session_id: str, event_ids: Sequence[str] | None = None,
) -> int:
    count = await event_rows.aupdate_status(
        session_id, to_status="dismissed", from_statuses=("staged", "queued"),
        event_ids=event_ids,
    )
    if count > 0:
        await broadcast_events_updated(session_id)
    return count
