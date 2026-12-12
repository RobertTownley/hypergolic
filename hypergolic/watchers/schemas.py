from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class SessionWatchInfo(BaseModel):
    id: str
    session_id: str
    watcher_id: str
    watcher_name: str
    watch_key: str
    params: dict[str, Any]
    status: str
    next_check_at: str
    last_checked_at: str | None = None
    consecutive_errors: int = 0
    last_error: str | None = None
    created_at: str


class SessionEventInfo(BaseModel):
    id: str
    session_id: str
    watcher_id: str
    watcher_name: str
    watch_key: str
    kind: str
    title: str
    body: str
    data: dict[str, Any] | None = None
    status: str
    created_at: str


class SessionWatchStateResponse(BaseModel):
    watches: list[SessionWatchInfo]
    events: list[SessionEventInfo]


class EventActionRequest(BaseModel):
    event_ids: list[str] | None = None
