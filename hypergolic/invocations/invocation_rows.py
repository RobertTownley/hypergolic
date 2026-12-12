from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import aliased

from hypergolic.db.engine import get_db, run_db
from hypergolic.db.models import DBToolApproval, DBToolInvocation


def insert(row: DBToolInvocation) -> None:
    with get_db() as db:
        db.add(row)


async def ainsert(row: DBToolInvocation) -> None:
    await run_db(lambda db: db.add(row))


def update_row(invocation_id: str, **values: Any) -> None:
    with get_db() as db:
        db.execute(update(DBToolInvocation).where(DBToolInvocation.id == invocation_id).values(**values))


async def aupdate_row(invocation_id: str, **values: Any) -> None:
    await run_db(lambda db: db.execute(
        update(DBToolInvocation).where(DBToolInvocation.id == invocation_id).values(**values)
    ))


def nested(
    session_id: str, tool_use_ids: list[str] | None = None,
) -> list[tuple[str, DBToolInvocation, str | None, str | None]]:
    parent = aliased(DBToolInvocation)
    query = (
        select(parent.tool_use_id, DBToolInvocation, DBToolApproval.decided_by, DBToolApproval.denial_reason)
        .join(parent, parent.id == DBToolInvocation.parent_id)
        .outerjoin(DBToolApproval, DBToolApproval.invocation_id == DBToolInvocation.id)
        .where(DBToolInvocation.session_id == session_id, parent.tool_use_id.is_not(None))
        .order_by(DBToolInvocation.started_at, DBToolInvocation.id)
    )
    if tool_use_ids is not None:
        query = query.where(parent.tool_use_id.in_(tool_use_ids))
    with get_db() as db:
        rows = db.execute(query)
        return [(tool_use_id, row, decided_by, reason) for tool_use_id, row, decided_by, reason in rows if tool_use_id is not None]
