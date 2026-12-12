from sqlalchemy import select, update

from hypergolic.db.engine import get_db, run_db
from hypergolic.db.models import MESSAGE_ORDER, MESSAGE_ORDER_DESC, DBMessage
from hypergolic.skills import activation_rows


def for_session(session_id: str) -> list[DBMessage]:
    with get_db() as db:
        return list(db.execute(
            select(DBMessage).where(DBMessage.session_id == session_id).order_by(*MESSAGE_ORDER)
        ).scalars())


def first_user(session_id: str) -> DBMessage | None:
    stmt = (
        select(DBMessage)
        .where(DBMessage.session_id == session_id, DBMessage.role == "user")
        .order_by(*MESSAGE_ORDER)
        .limit(1)
    )
    with get_db() as db:
        return db.execute(stmt).scalar_one_or_none()


def last(session_id: str, role: str | None = None) -> DBMessage | None:
    stmt = select(DBMessage).where(DBMessage.session_id == session_id, DBMessage.truncated.is_(False))
    if role is not None:
        stmt = stmt.where(DBMessage.role == role)
    with get_db() as db:
        return db.execute(stmt.order_by(*MESSAGE_ORDER_DESC).limit(1)).scalar_one_or_none()


def _insert_in_session(db, messages: tuple[DBMessage, ...]) -> None:
    for message in messages:
        db.add(message)
        db.flush()


def insert(*messages: DBMessage) -> None:
    with get_db() as db:
        _insert_in_session(db, messages)


async def ainsert(*messages: DBMessage) -> None:
    await run_db(lambda db: _insert_in_session(db, messages))


def truncate(session_id: str) -> None:
    with get_db() as db:
        activation_rows.deactivate_for_messages(
            db, session_id, DBMessage.truncated.is_(False)
        )
        db.execute(
            update(DBMessage)
            .where(DBMessage.session_id == session_id, DBMessage.truncated.is_(False))
            .values(truncated=True)
        )


def splice(session_id: str, retire_ids: list[str], message: DBMessage) -> None:
    with get_db() as db:
        if retire_ids:
            activation_rows.deactivate_for_messages(
                db, session_id, DBMessage.id.in_(retire_ids)
            )
            db.execute(update(DBMessage).where(DBMessage.id.in_(retire_ids)).values(truncated=True))
        db.execute(
            update(DBMessage)
            .where(DBMessage.session_id == session_id, DBMessage.sequence >= message.sequence)
            .values(sequence=DBMessage.sequence + 1)
        )
        db.add(message)
