from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, select
from sqlalchemy import update as sa_update

from hypergolic.db.engine import get_db, run_db
from hypergolic.db.models import DBSessionWatch


async def afetch(watch_id: str) -> DBSessionWatch | None:
    return await run_db(lambda db: db.get(DBSessionWatch, watch_id))


async def aget_target(session_id: str, watcher_id: str, watch_key: str) -> DBSessionWatch | None:
    return await run_db(lambda db: db.execute(
        select(DBSessionWatch).where(
            DBSessionWatch.session_id == session_id,
            DBSessionWatch.watcher_id == watcher_id,
            DBSessionWatch.watch_key == watch_key,
        )
    ).scalar_one_or_none())


def insert(row: DBSessionWatch) -> None:
    with get_db() as db:
        db.add(row)


async def ainsert(row: DBSessionWatch) -> None:
    await run_db(lambda db: db.add(row))


def for_session(session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionWatch]:
    stmt = select(DBSessionWatch).where(DBSessionWatch.session_id == session_id)
    if statuses:
        stmt = stmt.where(DBSessionWatch.status.in_(statuses))
    stmt = stmt.order_by(DBSessionWatch.created_at, DBSessionWatch.id)
    with get_db() as db:
        return list(db.execute(stmt).scalars())


async def afor_session(session_id: str, *, statuses: Collection[str] = ()) -> list[DBSessionWatch]:
    def _query(db) -> list[DBSessionWatch]:
        stmt = select(DBSessionWatch).where(DBSessionWatch.session_id == session_id)
        if statuses:
            stmt = stmt.where(DBSessionWatch.status.in_(statuses))
        stmt = stmt.order_by(DBSessionWatch.created_at, DBSessionWatch.id)
        return list(db.execute(stmt).scalars())

    return await run_db(_query)


async def adue(now: datetime, *, limit: int = 32) -> list[DBSessionWatch]:
    stmt = (
        select(DBSessionWatch)
        .where(DBSessionWatch.status == "active", DBSessionWatch.next_check_at <= now)
        .order_by(DBSessionWatch.next_check_at, DBSessionWatch.id)
        .limit(limit)
    )
    return await run_db(lambda db: list(db.execute(stmt).scalars()))


def update(watch_id: str, **values: Any) -> None:
    with get_db() as db:
        db.execute(sa_update(DBSessionWatch).where(DBSessionWatch.id == watch_id).values(**values))


async def aupdate(watch_id: str, **values: Any) -> None:
    await run_db(
        lambda db: db.execute(sa_update(DBSessionWatch).where(DBSessionWatch.id == watch_id).values(**values))
    )


async def acancel_matching(
    session_id: str,
    *,
    watcher_id: str | None = None,
    watch_key: str | None = None,
    watch_id: str | None = None,
) -> int:
    def _cancel(db) -> int:
        stmt = sa_update(DBSessionWatch).where(
            DBSessionWatch.session_id == session_id,
            DBSessionWatch.status == "active",
        )
        if watch_id is not None:
            stmt = stmt.where(DBSessionWatch.id == watch_id)
        if watcher_id is not None:
            stmt = stmt.where(DBSessionWatch.watcher_id == watcher_id)
        if watch_key is not None:
            stmt = stmt.where(DBSessionWatch.watch_key == watch_key)
        res = db.execute(stmt.values(status="cancelled"))
        return int(cast(CursorResult[Any], res).rowcount or 0)

    return await run_db(_cancel)
