from typing import Any, cast

from sqlalchemy import CursorResult, select
from sqlalchemy import delete as sa_delete
from sqlalchemy import update as sa_update
from sqlalchemy.exc import NoResultFound

from hypergolic.db.engine import get_db, run_db
from hypergolic.db.models import DBSession


def insert(row: DBSession) -> None:
    with get_db() as db:
        db.add(row)


def fetch(session_id: str) -> DBSession | None:
    with get_db() as db:
        return db.get(DBSession, session_id)


def fetch_one(session_id: str) -> DBSession:
    row = fetch(session_id)
    if row is None:
        raise NoResultFound(f"No session {session_id!r}")
    return row


def resolve_prefix(prefix: str) -> DBSession:
    if not prefix.strip():
        raise LookupError(f"no session matches {prefix!r}")
    escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    with get_db() as db:
        rows = list(db.execute(
            select(DBSession)
            .where((DBSession.id == prefix) | DBSession.id.ilike(f"{escaped}%", escape="\\"))
            .order_by((DBSession.id == prefix).desc(), DBSession.id)
            .limit(2)
        ).scalars())
    if not rows:
        raise LookupError(f"no session matches {prefix!r}")
    if len(rows) > 1 and rows[0].id != prefix:
        raise ValueError(f"{prefix!r} matches more than one session; give more of the id")
    return rows[0]


def find(**criteria: Any) -> list[DBSession]:
    with get_db() as db:
        return list(db.execute(
            select(DBSession).filter_by(**criteria).order_by(DBSession.created_at, DBSession.id)
        ).scalars())


async def afind(**criteria: Any) -> list[DBSession]:
    return await run_db(lambda db: list(db.execute(
        select(DBSession).filter_by(**criteria).order_by(DBSession.created_at, DBSession.id)
    ).scalars()))


async def atransition(session_id: str, from_status: str, **values: Any) -> bool:
    result = await run_db(lambda db: db.execute(
        sa_update(DBSession).where(DBSession.id == session_id, DBSession.status == from_status).values(**values)
    ))
    return bool(cast(CursorResult[Any], result).rowcount)


def claim_resume_flags() -> list[DBSession]:
    with get_db() as db:
        return list(db.execute(
            sa_update(DBSession).where(DBSession.resume_pending.is_(True))
            .values(resume_pending=False).returning(DBSession)
        ).scalars())


def delete(session_id: str) -> None:
    with get_db() as db:
        db.execute(sa_delete(DBSession).where(DBSession.id == session_id))


async def afetch(session_id: str) -> DBSession | None:
    return await run_db(lambda db: db.get(DBSession, session_id))


def fetch_prompt_blocks(session_id: str) -> list[dict[str, str]] | None:
    with get_db() as db:
        return db.execute(
            select(DBSession.prompt_blocks).where(DBSession.id == session_id)
        ).scalar_one_or_none()


async def afetch_prompt_blocks(session_id: str) -> list[dict[str, str]] | None:
    return await run_db(lambda db: db.execute(
        select(DBSession.prompt_blocks).where(DBSession.id == session_id)
    ).scalar_one_or_none())


def update(session_id: str, **values: Any) -> None:
    with get_db() as db:
        db.execute(sa_update(DBSession).where(DBSession.id == session_id).values(**values))


async def aupdate(session_id: str, **values: Any) -> None:
    await run_db(lambda db: db.execute(
        sa_update(DBSession).where(DBSession.id == session_id).values(**values)
    ))
