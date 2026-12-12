from __future__ import annotations

import asyncio

from hypergolic.db.models import DBSessionEvent, DBSessionWatch
from hypergolic.db.utils import to_iso_utc
from hypergolic.harness.app.lookup import scoped_watchers
from hypergolic.harness.app.state import get_app
from hypergolic.pins.restore import session_app
from hypergolic.sessions import session_rows
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.watchers.schemas import SessionEventInfo, SessionWatchInfo
from hypergolic.websocket.hub import get_hub


def _watcher_names_for(app, project_id: str | None) -> dict[str, str]:
    project = app.find_project(project_id) if project_id else None
    return {wid: w.name for wid, w in scoped_watchers(app, project).items()}


def watch_to_info(row: DBSessionWatch, names: dict[str, str]) -> SessionWatchInfo:
    return SessionWatchInfo(
        id=row.id,
        session_id=row.session_id,
        watcher_id=row.watcher_id,
        watcher_name=names.get(row.watcher_id, row.watcher_id),
        watch_key=row.watch_key,
        params=row.params,
        status=row.status,
        next_check_at=to_iso_utc(row.next_check_at),
        last_checked_at=to_iso_utc(row.last_checked_at) if row.last_checked_at else None,
        consecutive_errors=row.consecutive_errors,
        last_error=row.last_error,
        created_at=to_iso_utc(row.created_at),
    )


def event_to_info(row: DBSessionEvent) -> SessionEventInfo:
    return SessionEventInfo(
        id=row.id,
        session_id=row.session_id,
        watcher_id=row.watcher_id,
        watcher_name=row.watcher_name,
        watch_key=row.watch_key,
        kind=row.kind,
        title=row.title,
        body=row.body,
        data=row.data,
        status=row.status,
        created_at=to_iso_utc(row.created_at),
    )


async def build_watch_infos(session_id: str) -> list[SessionWatchInfo]:
    app = (await session_app(session_id)) or get_app()
    db_sess = await session_rows.afetch(session_id)
    names = _watcher_names_for(app, db_sess.project_id if db_sess else None)
    rows = await watch_rows.afor_session(session_id, statuses=("active",))
    return [watch_to_info(r, names) for r in rows]


async def broadcast_watches_updated(session_id: str) -> None:
    infos = await build_watch_infos(session_id)
    await get_hub().send({
        "type": "session_watches_updated",
        "role": "system",
        "session_id": session_id,
        "content": [{
            "watches": [i.model_dump(mode="json") for i in infos],
            "active_count": len(infos),
        }],
    })


async def broadcast_events_updated(session_id: str) -> None:
    pending = await event_rows.afor_session(session_id, statuses=("staged", "queued"))
    staged = [event_to_info(r).model_dump(mode="json") for r in pending if r.status == "staged"]
    queued_count = sum(1 for r in pending if r.status == "queued")
    await asyncio.shield(get_hub().send({
        "type": "session_events_updated",
        "role": "system",
        "session_id": session_id,
        "content": [{
            "events": staged,
            "staged_count": len(staged),
            "queued_count": queued_count,
        }],
    }))
