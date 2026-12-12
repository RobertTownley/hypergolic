import asyncio

from hypergolic.enums import SessionStatus
from hypergolic.messages.types import BroadcastEvent, BroadcastFn
from hypergolic.sessions import session_rows

TERMINAL_STATUSES = frozenset(
    {SessionStatus.CONCLUDED, SessionStatus.INTERRUPTED}
)

#: Cards (approvals and questions) open per session, and the status the session
#: would show without them. An approval raised outside the tool loop (a broker
#: command run by a backgrounded process) outlives the call that raised it while
#: the loop keeps going: its THINKING/TOOL_USE/IDLE updates must not paint over
#: the waiting status, or the session list hides a card nobody has seen.
_open_cards: dict[str, list[SessionStatus]] = {}
_underlying: dict[str, SessionStatus] = {}
_PASS_THROUGH = TERMINAL_STATUSES | {SessionStatus.ERROR}
WAITING_STATUSES = frozenset({SessionStatus.AWAITING_APPROVAL, SessionStatus.AWAITING_INPUT})


def has_open_cards(session_id: str) -> bool:
    return bool(_open_cards.get(session_id))


def _shown(session_id: str) -> SessionStatus | None:
    cards = _open_cards.get(session_id)
    if not cards:
        return None
    if SessionStatus.AWAITING_APPROVAL in cards:
        return SessionStatus.AWAITING_APPROVAL
    return SessionStatus.AWAITING_INPUT


async def session_ended(session_id: str) -> bool:
    row = await session_rows.afetch(session_id)
    if row is None:
        return False
    return row.concluded_at is not None or SessionStatus(row.status) in TERMINAL_STATUSES


def get_session_status(session_id: str) -> SessionStatus:
    return SessionStatus(session_rows.fetch_one(session_id).status)


async def aget_session_status(session_id: str) -> SessionStatus:
    row = await session_rows.afetch(session_id)
    if row is None:
        raise LookupError(f"Session {session_id!r} not found")
    return SessionStatus(row.status)


async def finalize_turn(session_id: str, broadcast: BroadcastFn) -> None:
    row = await session_rows.afetch(session_id)
    if row is not None and SessionStatus(row.status) not in TERMINAL_STATUSES:
        await set_session_status_and_broadcast(session_id, SessionStatus.IDLE, broadcast)


def set_session_status(session_id: str, status: SessionStatus) -> None:
    session_rows.update(session_id, status=status)


async def set_session_status_and_broadcast(
    session_id: str,
    status: SessionStatus,
    broadcast: BroadcastFn,
) -> None:
    waiting = _shown(session_id)
    if waiting is not None and status not in WAITING_STATUSES:
        _underlying[session_id] = status
        if status not in _PASS_THROUGH:
            status = waiting
    await _write_and_broadcast(session_id, status, broadcast)


async def approval_opened(
    session_id: str, broadcast: BroadcastFn, waiting: SessionStatus = SessionStatus.AWAITING_APPROVAL,
) -> None:
    """Show *waiting* until every open card for the session closes; approvals outrank questions."""
    first = not _open_cards.get(session_id)
    _open_cards.setdefault(session_id, []).append(waiting)
    if first:
        row = await session_rows.afetch(session_id)
        current = SessionStatus(row.status) if row is not None else SessionStatus.TOOL_USE
        if current in WAITING_STATUSES:
            current = SessionStatus.IDLE
        _underlying.setdefault(session_id, current)
    await _write_and_broadcast(session_id, _shown(session_id) or waiting, broadcast)


async def approval_closed(
    session_id: str, broadcast: BroadcastFn, waiting: SessionStatus = SessionStatus.AWAITING_APPROVAL,
) -> None:
    """Restore what the session last asked to show once its last card closes."""
    before = _shown(session_id)
    cards = _open_cards.get(session_id, [])
    if waiting in cards:
        cards.remove(waiting)
    if cards:
        after = _shown(session_id)
        if after is not None and after != before:
            await _write_and_broadcast(session_id, after, broadcast)
        return
    _open_cards.pop(session_id, None)
    status = _underlying.pop(session_id, SessionStatus.TOOL_USE)
    await _write_and_broadcast(session_id, status, broadcast)
    if status == SessionStatus.IDLE:
        from hypergolic.watchers.inbox import schedule_inbox_drain

        schedule_inbox_drain(session_id)


async def _write_and_broadcast(
    session_id: str, status: SessionStatus, broadcast: BroadcastFn,
) -> None:
    await asyncio.gather(
        session_rows.aupdate(session_id, status=status),
        broadcast(
            BroadcastEvent(
                type="session_status_change",
                role="system",
                content=[{"status": status.value}],
                session_id=session_id,
            )
        ),
    )
