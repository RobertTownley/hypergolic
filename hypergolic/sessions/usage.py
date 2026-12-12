from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select

from hypergolic.db.engine import get_db
from hypergolic.db.models import DBSession


@dataclass(frozen=True)
class SessionUsage:
    models: Mapping[str, int] = field(default_factory=dict)
    roles: Mapping[str, int] = field(default_factory=dict)
    projects: Mapping[str, int] = field(default_factory=dict)
    last_session_at: Mapping[str, datetime] = field(default_factory=dict)


_startup_usage = SessionUsage()


def compute_session_usage() -> SessionUsage:
    with get_db() as db:
        models = dict(
            db.execute(
                select(DBSession.model, func.count())
                .where(DBSession.parent_id.is_(None))
                .group_by(DBSession.model)
            ).tuples().all()
        )
        roles = dict(
            db.execute(
                select(DBSession.role, func.count())
                .where(DBSession.parent_id.is_(None))
                .group_by(DBSession.role)
            ).tuples().all()
        )
        projects = dict(
            db.execute(
                select(DBSession.project_id, func.count())
                .where(DBSession.parent_id.is_(None))
                .group_by(DBSession.project_id)
            ).tuples().all()
        )
        last_session_at = dict(
            db.execute(
                select(DBSession.project_id, func.max(DBSession.created_at))
                .group_by(DBSession.project_id)
            ).tuples().all()
        )
    return SessionUsage(
        models=models,
        roles=roles,
        projects=projects,
        last_session_at=last_session_at,
    )


def load_startup_usage() -> SessionUsage:
    global _startup_usage
    _startup_usage = compute_session_usage()
    return _startup_usage


def get_session_usage() -> SessionUsage:
    return _startup_usage


def set_session_usage(usage: SessionUsage) -> None:
    global _startup_usage
    _startup_usage = usage


def reset_session_usage() -> None:
    global _startup_usage
    _startup_usage = SessionUsage()


def order_by_default_and_usage[T](
    items: Iterable[T],
    key: Callable[[T], str],
    default_key: str | None,
    usage_counts: Mapping[str, int],
) -> list[T]:
    indexed = list(enumerate(items))
    indexed.sort(
        key=lambda pair: (
            0 if default_key is not None and key(pair[1]) == default_key else 1,
            -usage_counts.get(key(pair[1]), 0),
            pair[0],
        )
    )
    return [item for _, item in indexed]
