from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from hypergolic.db.models import DBSessionWatch
from hypergolic.harness.app.lookup import scoped_watchers
from hypergolic.harness.app.state import app_context, get_app
from hypergolic.harness.primitives.watcher import WatchContext, Watcher
from hypergolic.pins.restore import session_app
from hypergolic.sessions.operations import load_session
from hypergolic.sessions.status import session_ended
from hypergolic.watchers import watch_rows
from hypergolic.watchers.broadcasts import broadcast_watches_updated
from hypergolic.watchers.inbox import ingest_watch_events, reconcile_queued_events
from hypergolic.watchers.service import bind_poller_nudge, serialize_state

logger = logging.getLogger(__name__)

POLL_TICK_SECONDS = 1.0
MAX_CONCURRENT_POLLS = 8
MAX_BACKOFF = timedelta(minutes=15)

_in_flight: set[str] = set()


def _deserialize_state(watcher: Watcher, raw_state: dict[str, Any] | None) -> Any:
    if watcher.state_schema is not None:
        if raw_state is None:
            return watcher.state_schema()
        return watcher.state_schema.model_validate(raw_state)
    return raw_state


async def _poll_single(row: DBSessionWatch, now: datetime) -> None:
    if await session_ended(row.session_id):
        await watch_rows.acancel_matching(row.session_id, watch_id=row.id)
        await broadcast_watches_updated(row.session_id)
        return

    app = (await session_app(row.session_id)) or get_app()
    with app_context(app):
        session = await asyncio.to_thread(load_session, row.session_id)
        project = app.find_project(session.project_id)
        watcher = scoped_watchers(app, project).get(row.watcher_id)
        if watcher is None:
            logger.warning(
                "Watcher '%s' on session %s is no longer registered; cancelling watch %s",
                row.watcher_id, row.session_id, row.id,
            )
            await watch_rows.acancel_matching(row.session_id, watch_id=row.id)
            await broadcast_watches_updated(row.session_id)
            return

        watch_ctx = WatchContext(
            session=session,
            project_path=Path(session.project_path),
            workspace_path=Path(session.workspace_path),
        )
        try:
            params = watcher.params_schema.model_validate(row.params)
            state = _deserialize_state(watcher, row.state)
            result = await watcher.poll(params, state, watch_ctx)
        except Exception as exc:
            errors = row.consecutive_errors + 1
            backoff = min(watcher.interval * (2 ** min(errors, 4)), MAX_BACKOFF)
            logger.warning(
                "Watcher '%s' (%s) failed on session %s (attempt %d): %s",
                row.watcher_id, row.watch_key, row.session_id, errors, exc,
            )
            await watch_rows.aupdate(
                row.id,
                consecutive_errors=errors,
                last_error=f"{type(exc).__name__}: {exc}",
                last_checked_at=now,
                next_check_at=now + backoff,
            )
            await broadcast_watches_updated(row.session_id)
            return

    next_state = serialize_state(result.state) if result.state is not None else row.state
    had_error = row.consecutive_errors > 0
    if result.status == "complete":
        await watch_rows.aupdate(
            row.id,
            status="completed",
            state=next_state,
            last_checked_at=now,
            consecutive_errors=0,
            last_error=None,
        )
        await broadcast_watches_updated(row.session_id)
    else:
        delay = result.next_in if result.next_in is not None else watcher.interval
        await watch_rows.aupdate(
            row.id,
            state=next_state,
            last_checked_at=now,
            next_check_at=now + delay,
            consecutive_errors=0,
            last_error=None,
        )
        if had_error:
            await broadcast_watches_updated(row.session_id)

    if result.events:
        await ingest_watch_events(row, watcher, result.events)


async def poll_due_watches(now: datetime | None = None) -> int:
    ts = now or datetime.now(UTC)
    due = [r for r in await watch_rows.adue(ts) if r.id not in _in_flight]
    if not due:
        return 0
    sem = asyncio.Semaphore(MAX_CONCURRENT_POLLS)

    async def _run(row: DBSessionWatch) -> None:
        _in_flight.add(row.id)
        try:
            async with sem:
                await _poll_single(row, ts)
        finally:
            _in_flight.discard(row.id)

    await asyncio.gather(*(_run(r) for r in due))
    return len(due)


async def run_watcher_poller() -> None:
    nudge = asyncio.Event()
    bind_poller_nudge(nudge)
    try:
        try:
            await reconcile_queued_events()
        except Exception:
            logger.exception("Failed to reconcile queued watcher events on startup")
        while True:
            try:
                await poll_due_watches()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unexpected error in watcher poller loop")
            try:
                await asyncio.wait_for(nudge.wait(), timeout=POLL_TICK_SECONDS)
                nudge.clear()
            except TimeoutError:
                pass
    finally:
        bind_poller_nudge(None)
