from __future__ import annotations

from collections.abc import Collection
from typing import Any, cast

from sqlalchemy import CursorResult, select
from sqlalchemy import update as sa_update

from hypergolic.db.engine import get_db, run_db
from hypergolic.db.models import DBSessionEvent


def insert(*rows: DBSessionEvent) -> None:
    with get_db() as db:
        for row in rows:
            db.add(row)


async def ainsert(*rows: DBSessionEvent) -> None:
    def _add(db) -> None:
        for row in rows:
            db.add(row)

    await run_db(_add)


def for_session(session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionEvent]:
    stmt = select(DBSessionEvent).where(DBSessionEvent.session_id == session_id)
    if statuses:
        stmt = stmt.where(DBSessionEvent.status.in_(statuses))
    stmt = stmt.order_by(DBSessionEvent.created_at, DBSessionEvent.id)
    with get_db() as db:
        return list(db.execute(stmt).scalars())


async def afor_session(session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionEvent]:
    def _query(db) -> list[DBSessionEvent]:
        stmt = select(DBSessionEvent).where(DBSessionEvent.session_id == session_id)
        if statuses:
            stmt = stmt.where(DBSessionEvent.status.in_(statuses))
        stmt = stmt.order_by(DBSessionEvent.created_at, DBSessionEvent.id)
        return list(db.execute(stmt).scalars())

    return await run_db(_query)


async def aqueued_session_ids() -> list[str]:
    stmt = select(DBSessionEvent.session_id).where(DBSessionEvent.status == "queued").distinct()
    return await run_db(lambda db: list(db.execute(stmt).scalars()))


async def aupdate_status(
    session_id: str,
    *,
    to_status: str,
    from_statuses: Collection[str] = (),
    event_ids: Collection[str] | None = None,
) -> int:
    def _update(db) -> int:
        stmt = sa_update(DBSessionEvent).where(DBSessionEvent.session_id == session_id)
        if from_statuses:
            stmt = stmt.where(DBSessionEvent.status.in_(from_statuses))
        if event_ids is not None:
            if not event_ids:
                return 0
            stmt = stmt.where(DBSessionEvent.id.in_(event_ids))
        res = db.execute(stmt.values(status=to_status))
        return int(cast(CursorResult[Any], res).rowcount or 0)

    return await run_db(_update)
