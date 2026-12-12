from __future__ import annotations

from collections.abc import Collection
from typing import Any

from sqlalchemy import JSON, Text, case, cast, exists, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from hypergolic.db.engine import get_db, run_db
from hypergolic.db.models import DBMessage, DBSkillActivation

_NUL_ESCAPE_RE = r"(?<!\\)((?:\\\\)*)\\u0000"


async def record(session_id: str, skill_id: str, tool_use_id: str | None) -> None:
    stmt = insert(DBSkillActivation).values(
        session_id=session_id, skill_id=skill_id, tool_use_id=tool_use_id
    )
    stmt = stmt.on_conflict_do_update(
        constraint="uq_skill_activations_session_skill",
        set_={
            "tool_use_id": tool_use_id,
            "deactivated_at": None,
            "updated_at": func.now(),
        },
    )
    await run_db(lambda db: db.execute(stmt))


def _skill_ids_stmt(session_id: str):
    return (
        select(DBSkillActivation.skill_id)
        .where(
            DBSkillActivation.session_id == session_id,
            DBSkillActivation.deactivated_at.is_(None),
        )
        .order_by(DBSkillActivation.created_at, DBSkillActivation.id)
    )


def skill_ids(session_id: str) -> list[str]:
    with get_db() as db:
        return [r[0] for r in db.execute(_skill_ids_stmt(session_id))]


async def askill_ids(session_id: str) -> list[str]:
    return await run_db(lambda db: [r[0] for r in db.execute(_skill_ids_stmt(session_id))])


def deactivate_for_messages(
    db: Session, session_id: str, *message_criteria: Any
) -> None:
    has_active = db.execute(
        select(DBSkillActivation.id)
        .where(
            DBSkillActivation.session_id == session_id,
            DBSkillActivation.deactivated_at.is_(None),
            DBSkillActivation.tool_use_id.is_not(None),
        )
        .limit(1)
    ).first()
    if has_active is None:
        return
    content_text = cast(DBMessage.content, Text)
    safe_content = case(
        (func.json_typeof(DBMessage.content) != "array", cast(literal("[]"), JSON)),
        (
            func.strpos(content_text, r"\u0000") > 0,
            cast(func.regexp_replace(content_text, _NUL_ESCAPE_RE, r"\1", "g"), JSON),
        ),
        else_=DBMessage.content,
    )
    elem = func.json_array_elements(safe_content).table_valued("value").lateral("b")
    summarized = exists(
        select(1)
        .select_from(DBMessage)
        .join(elem, literal(True))
        .where(
            DBMessage.session_id == DBSkillActivation.session_id,
            DBMessage.role == "user",
            *message_criteria,
            elem.c.value.op("->>")("type") == "tool_result",
            elem.c.value.op("->>")("tool_use_id") == DBSkillActivation.tool_use_id,
        )
    )
    db.execute(
        update(DBSkillActivation)
        .where(
            DBSkillActivation.session_id == session_id,
            DBSkillActivation.deactivated_at.is_(None),
            DBSkillActivation.tool_use_id.is_not(None),
            summarized,
        )
        .values(deactivated_at=func.now())
    )


def loaded_by(session_id: str, tool_use_ids: Collection[str]) -> list[str]:
    if not tool_use_ids:
        return []
    with get_db() as db:
        rows = db.execute(
            select(DBSkillActivation.skill_id)
            .where(
                DBSkillActivation.session_id == session_id,
                DBSkillActivation.deactivated_at.is_(None),
                DBSkillActivation.tool_use_id.in_(tool_use_ids),
            )
            .order_by(DBSkillActivation.created_at, DBSkillActivation.id)
        )
        return [r[0] for r in rows]
