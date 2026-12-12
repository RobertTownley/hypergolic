from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from typing import Any

import pytest

from hypergolic.db.models import DBSessionEvent, DBSessionWatch
from hypergolic.watchers import event_rows, watch_rows


class FakeWatchRows:
    module = watch_rows
    names = (
        "afetch", "aget_target", "insert", "ainsert",
        "for_session", "afor_session", "adue", "update", "aupdate",
        "acancel_matching",
    )

    def __init__(self, insert_defaults: Any) -> None:
        self.rows: list[DBSessionWatch] = []
        self._insert_defaults = insert_defaults

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in self.names:
            monkeypatch.setattr(self.module, name, getattr(self, name))

    async def afetch(self, watch_id: str) -> DBSessionWatch | None:
        return next((r for r in self.rows if r.id == watch_id), None)

    async def aget_target(self, session_id: str, watcher_id: str, watch_key: str) -> DBSessionWatch | None:
        return next(
            (r for r in self.rows if (r.session_id, r.watcher_id, r.watch_key) == (session_id, watcher_id, watch_key)),
            None,
        )

    def insert(self, row: DBSessionWatch) -> None:
        self._insert_defaults(row)
        self.rows.append(row)

    async def ainsert(self, row: DBSessionWatch) -> None:
        self.insert(row)

    def for_session(self, session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionWatch]:
        return sorted(
            (r for r in self.rows if r.session_id == session_id and (not statuses or r.status in statuses)),
            key=lambda r: (r.created_at, r.id),
        )

    async def afor_session(self, session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionWatch]:
        return self.for_session(session_id, statuses=statuses)

    async def adue(self, now: datetime, *, limit: int = 32) -> list[DBSessionWatch]:
        due = sorted(
            (r for r in self.rows if r.status == "active" and r.next_check_at <= now),
            key=lambda r: (r.next_check_at, r.id),
        )
        return due[:limit]

    def update(self, watch_id: str, **values: Any) -> None:
        row = next((r for r in self.rows if r.id == watch_id), None)
        for key, value in values.items() if row else ():
            setattr(row, key, value)

    async def aupdate(self, watch_id: str, **values: Any) -> None:
        self.update(watch_id, **values)

    async def acancel_matching(
        self,
        session_id: str,
        *,
        watcher_id: str | None = None,
        watch_key: str | None = None,
        watch_id: str | None = None,
    ) -> int:
        count = 0
        for row in self.rows:
            if row.session_id != session_id or row.status != "active":
                continue
            if watch_id is not None and row.id != watch_id:
                continue
            if watcher_id is not None and row.watcher_id != watcher_id:
                continue
            if watch_key is not None and row.watch_key != watch_key:
                continue
            row.status = "cancelled"
            count += 1
        return count


class FakeEventRows:
    module = event_rows
    names = ("insert", "ainsert", "for_session", "afor_session", "aqueued_session_ids", "aupdate_status")

    def __init__(self, insert_defaults: Any) -> None:
        self.rows: list[DBSessionEvent] = []
        self._insert_defaults = insert_defaults

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in self.names:
            monkeypatch.setattr(self.module, name, getattr(self, name))

    def insert(self, *rows: DBSessionEvent) -> None:
        for row in rows:
            self._insert_defaults(row)
            self.rows.append(row)

    async def ainsert(self, *rows: DBSessionEvent) -> None:
        self.insert(*rows)

    def for_session(self, session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionEvent]:
        return sorted(
            (r for r in self.rows if r.session_id == session_id and (not statuses or r.status in statuses)),
            key=lambda r: (r.created_at, r.id),
        )

    async def afor_session(self, session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionEvent]:
        return self.for_session(session_id, statuses=statuses)

    async def aqueued_session_ids(self) -> list[str]:
        return sorted({r.session_id for r in self.rows if r.status == "queued"})

    async def aupdate_status(
        self,
        session_id: str,
        *,
        to_status: str,
        from_statuses: Collection[str] = (),
        event_ids: Collection[str] | None = None,
    ) -> int:
        if event_ids is not None and not event_ids:
            return 0
        count = 0
        for row in self.rows:
            if row.session_id != session_id:
                continue
            if from_statuses and row.status not in from_statuses:
                continue
            if event_ids is not None and row.id not in event_ids:
                continue
            row.status = to_status
            count += 1
        return count
