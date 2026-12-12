from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from hypergolic.db.models import DBSessionWatch
from hypergolic.harness.app.lookup import after_tool_hooks_for, scoped_watchers
from hypergolic.harness.app.state import app_context, get_app
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.harness.primitives.watcher import WatchContext, Watcher
from hypergolic.ids import new_id
from hypergolic.pins.restore import session_app
from hypergolic.schemas import Session
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.watchers.broadcasts import (
    broadcast_events_updated,
    broadcast_watches_updated,
)

logger = logging.getLogger(__name__)

_nudge_event: asyncio.Event | None = None


def bind_poller_nudge(ev: asyncio.Event | None) -> None:
    global _nudge_event
    _nudge_event = ev


def nudge_poller() -> None:
    if _nudge_event is not None:
        _nudge_event.set()


def serialize_state(state: Any) -> dict[str, Any] | None:
    if state is None:
        return None
    if isinstance(state, BaseModel):
        return state.model_dump(mode="json")
    if isinstance(state, Mapping):
        return dict(state)
    return {"value": state}


async def _seed_state(
    watcher: Watcher, parsed: BaseModel, watch_ctx: WatchContext, app: Any,
) -> dict[str, Any] | None:
    with app_context(app):
        if watcher.seed is not None:
            seeded = await watcher.seed(parsed, watch_ctx)
            return serialize_state(seeded)
        if watcher.state_schema is not None:
            return serialize_state(watcher.state_schema())
    return None


async def attach_watch(
    session: Session,
    watcher_id: str,
    raw_params: BaseModel | Mapping[str, Any] | None = None,
) -> DBSessionWatch:
    app = (await session_app(session.id)) or get_app()
    project = app.find_project(session.project_id)
    watcher = scoped_watchers(app, project).get(watcher_id)
    if watcher is None:
        raise KeyError(f"Watcher '{watcher_id}' is not registered")

    if isinstance(raw_params, watcher.params_schema):
        parsed = raw_params
    else:
        parsed = watcher.params_schema.model_validate(raw_params or {})

    watch_key = watcher.key(parsed)
    dumped_params = parsed.model_dump(mode="json")
    watch_ctx = WatchContext(
        session=session,
        project_path=Path(session.project_path),
        workspace_path=Path(session.workspace_path),
    )
    next_check = datetime.now(UTC) + watcher.interval
    existing = await watch_rows.aget_target(session.id, watcher.id, watch_key)

    if existing is not None:
        updates: dict[str, Any] = {
            "params": dumped_params,
            "next_check_at": next_check,
            "consecutive_errors": 0,
            "last_error": None,
        }
        if existing.status != "active":
            updates["state"] = await _seed_state(watcher, parsed, watch_ctx, app)
            updates["status"] = "active"
        await watch_rows.aupdate(existing.id, **updates)
        refetched = await watch_rows.afetch(existing.id)
        assert refetched is not None
        row = refetched
    else:
        state = await _seed_state(watcher, parsed, watch_ctx, app)
        row = DBSessionWatch(
            id=new_id(),
            session_id=session.id,
            watcher_id=watcher.id,
            watch_key=watch_key,
            params=dumped_params,
            state=state,
            status="active",
            next_check_at=next_check,
        )
        await watch_rows.ainsert(row)

    await broadcast_watches_updated(session.id)
    nudge_poller()
    return row


async def cancel_watch(
    session_id: str,
    *,
    watcher_id: str | None = None,
    watch_key: str | None = None,
    watch_id: str | None = None,
) -> int:
    count = await watch_rows.acancel_matching(
        session_id, watcher_id=watcher_id, watch_key=watch_key, watch_id=watch_id,
    )
    if count > 0:
        await broadcast_watches_updated(session_id)
    return count


async def cleanup_session_watches(session_id: str) -> None:
    cancelled = await watch_rows.acancel_matching(session_id)
    dismissed = await event_rows.aupdate_status(
        session_id, to_status="dismissed", from_statuses=("staged", "queued"),
    )
    if cancelled > 0:
        await broadcast_watches_updated(session_id)
    if dismissed > 0:
        await broadcast_events_updated(session_id)


async def run_after_tool_hooks(
    tool_ids: Sequence[str],
    parsed_input: Any,
    result: ToolResult,
    ctx: ToolContext,
) -> None:
    if result.is_error:
        return
    app = get_app()
    project = app.find_project(ctx.session.project_id)
    seen: set[str] = set()
    for tid in tool_ids:
        if tid in seen:
            continue
        seen.add(tid)
        for hook in after_tool_hooks_for(app, project, tid):
            try:
                await hook(parsed_input, result, ctx)
            except Exception:
                logger.warning("after_tool hook for '%s' failed", tid, exc_info=True)
