from __future__ import annotations

from fastapi import APIRouter, HTTPException

from hypergolic.watchers import event_rows
from hypergolic.watchers.broadcasts import build_watch_infos, event_to_info
from hypergolic.watchers.inbox import dismiss_events, wake_staged_events
from hypergolic.watchers.schemas import (
    EventActionRequest,
    SessionWatchStateResponse,
)
from hypergolic.watchers.service import cancel_watch

router = APIRouter()


@router.get("/{session_id}/watches", response_model=SessionWatchStateResponse)
async def get_session_watches(session_id: str) -> SessionWatchStateResponse:
    watches = await build_watch_infos(session_id)
    staged = await event_rows.afor_session(session_id, statuses=("staged",))
    return SessionWatchStateResponse(
        watches=watches,
        events=[event_to_info(r) for r in staged],
    )


@router.delete("/{session_id}/watches/{watch_id}")
async def delete_session_watch(session_id: str, watch_id: str) -> dict[str, object]:
    cancelled = await cancel_watch(session_id, watch_id=watch_id)
    if cancelled == 0:
        raise HTTPException(status_code=404, detail=f"Active watch {watch_id!r} not found")
    return {"status": "cancelled", "watch_id": watch_id}


@router.post("/{session_id}/events/wake")
async def wake_session_events_endpoint(
    session_id: str, req: EventActionRequest | None = None,
) -> dict[str, object]:
    ids = req.event_ids if req else None
    count = await wake_staged_events(session_id, event_ids=ids)
    return {"status": "ok", "count": count}


@router.post("/{session_id}/events/dismiss")
async def dismiss_session_events_endpoint(
    session_id: str, req: EventActionRequest | None = None,
) -> dict[str, object]:
    ids = req.event_ids if req else None
    count = await dismiss_events(session_id, event_ids=ids)
    return {"status": "ok", "count": count}
