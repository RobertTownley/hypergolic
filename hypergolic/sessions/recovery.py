"""Startup recovery for sessions left in flight by a server restart.

In-flight work (streaming turns, pending tool results, dispatch futures
awaiting a child's conclude) lives in server memory and dies with the
process. Message-sequence repair in ``messages.persistence`` already
synthesizes error tool_results for dangling tool_use blocks on the next
load; this module fixes the session *statuses* so nothing stays stuck:

- Dispatched children (``parent_id`` set) become INTERRUPTED — their
  parent's awaiting future is gone, so the dispatch can never resolve.
- Top-level sessions become IDLE and are flagged ``resume_pending``, so
  the next WebSocket connection picks the turn back up (see
  ``sessions.resume``).

- CLI-origin sessions become IDLE without the resume flag: another
  process (``hypergolic run``) owns their turns, and this server has no
  business re-driving them.
- Sessions whose workspace was still provisioning (``workspace_status``
  short of a terminal) get provisioning scheduled again: the daemon thread
  that drove it died with the process, and ``wait_for_ready`` would
  otherwise spin to its timeout on a status nothing advances.
"""
from __future__ import annotations

import logging
import shutil
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import select, update

from hypergolic.db.engine import get_db
from hypergolic.db.models import DBSession
from hypergolic.enums import SessionStatus
from hypergolic.git.sandbox_repo import delete_hypergolic_ref
from hypergolic.git.workspace_lifecycle import (
    schedule_create_and_seed,
    schedule_teardown,
    set_workspace_status,
)
from hypergolic.harness.app.state import get_app
from hypergolic.schemas import REVIEW_QUESTION_ORIGIN
from hypergolic.sessions.operations import seed_callback_for

logger = logging.getLogger(__name__)

IN_FLIGHT_STATUSES = frozenset(
    {
        SessionStatus.THINKING,
        SessionStatus.STREAMING,
        SessionStatus.RETRYING,
        SessionStatus.TOOL_USE,
        SessionStatus.TRUNCATING,
        SessionStatus.AWAITING_APPROVAL,
        SessionStatus.AWAITING_INPUT,
    }
)

STRANDED_WORKSPACE_STATUSES = frozenset(
    {"pending", "creating", "starting_sandbox", "cloning", "seeding"}
)

SETTLED_STATUSES = frozenset({SessionStatus.CONCLUDED, SessionStatus.INTERRUPTED})


def _clear_workspace(path: str | None) -> None:
    if not path or not Path(path).is_dir():
        return
    for child in Path(path).iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def recover_stranded_workspaces() -> int:
    """Re-drive provisioning for sessions whose worker thread died mid-flight."""
    settled = [s.value for s in SETTLED_STATUSES]
    with get_db() as db:
        rows = db.execute(
            select(
                DBSession.id, DBSession.project_id, DBSession.base_branch,
                DBSession.workspace_path,
            ).where(
                DBSession.workspace_status.in_(STRANDED_WORKSPACE_STATUSES),
                DBSession.status.not_in(settled),
            )
        ).all()
    app = get_app()
    for sid, project_id, base_branch, workspace_path in rows:
        project = app.find_project(project_id)
        if project is None or not base_branch:
            set_workspace_status(sid, "create_failed")
            continue
        _clear_workspace(workspace_path)
        schedule_create_and_seed(
            session_id=sid, project_id=project_id, project_path=Path(project.path),
            base_branch=base_branch, seed_callback=seed_callback_for(project, sid),
        )
    if rows:
        logger.warning(
            "Re-provisioning %d workspace(s) stranded by restart: %s",
            len(rows), [sid for sid, *_ in rows],
        )
    return len(rows)


def _cleanup_stranded_review_question_workspaces(
    rows: Sequence[tuple[str, str, str | None, str | None]],
) -> None:
    try:
        app = get_app()
    except Exception:
        app = None
    for sid, project_id, workspace_path, workspace_branch in rows:
        if workspace_path:
            schedule_teardown(session_id=sid, workspace_path=workspace_path)
        if workspace_branch and app is not None:
            project = app.find_project(project_id)
            if project is not None:
                try:
                    delete_hypergolic_ref(
                        Path(project.path), project_id, workspace_branch, archive_for=sid,
                    )
                except Exception:
                    logger.warning(
                        "Could not delete stranded review-question ref %s for %s",
                        workspace_branch, sid, exc_info=True,
                    )


def recover_in_flight_sessions() -> int:
    """Reset sessions stranded in flight by a restart. Returns rows fixed."""
    in_flight = [s.value for s in IN_FLIGHT_STATUSES]
    settled = [s.value for s in SETTLED_STATUSES]
    with get_db() as db:
        rq_rows = [
            (sid, proj_id, ws_path, ws_branch)
            for sid, proj_id, ws_path, ws_branch in db.execute(
                select(
                    DBSession.id,
                    DBSession.project_id,
                    DBSession.workspace_path,
                    DBSession.workspace_branch,
                ).where(
                    DBSession.origin == REVIEW_QUESTION_ORIGIN,
                    DBSession.status.not_in(settled),
                )
            ).all()
        ]
        rq_ids = {sid for sid, *_ in rq_rows}
        if rq_ids:
            db.execute(
                update(DBSession)
                .where(DBSession.id.in_(rq_ids))
                .values(
                    status=SessionStatus.INTERRUPTED.value,
                    workspace_status=None,
                    workspace_branch=None,
                )
            )

        rows = [
            r
            for r in db.execute(
                select(DBSession.id, DBSession.parent_id, DBSession.origin).where(
                    DBSession.status.in_(in_flight)
                )
            ).all()
            if r[0] not in rq_ids
        ]
        children = [sid for sid, parent_id, _ in rows if parent_id]
        top_level = [sid for sid, parent_id, origin in rows if not parent_id and origin != "cli"]
        cli_owned = [sid for sid, parent_id, origin in rows if not parent_id and origin == "cli"]
        if children:
            db.execute(
                update(DBSession)
                .where(DBSession.id.in_(children))
                .values(status=SessionStatus.INTERRUPTED.value)
            )
        if top_level:
            db.execute(
                update(DBSession)
                .where(DBSession.id.in_(top_level))
                .values(status=SessionStatus.IDLE.value, resume_pending=True)
            )
        if cli_owned:
            db.execute(
                update(DBSession)
                .where(DBSession.id.in_(cli_owned))
                .values(status=SessionStatus.IDLE.value)
            )
    if rq_rows:
        _cleanup_stranded_review_question_workspaces(rq_rows)
    total = len(rows) + len(rq_ids)
    if total:
        logger.warning(
            "Recovered %d session(s) after restart "
            "(interrupted children: %s; review Q&A: %s; idled top-level, pending resume: %s)",
            total, children, sorted(rq_ids), top_level,
        )
    return total
