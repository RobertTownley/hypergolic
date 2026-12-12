from __future__ import annotations

import pytest

from hypergolic.enums import SessionStatus
from hypergolic.schemas import REVIEW_QUESTION_ORIGIN
from hypergolic.sessions import session_rows
from hypergolic.sessions.recovery import (
    recover_in_flight_sessions,
    recover_stranded_workspaces,
)
from tests.conftest import make_project, make_session

pytestmark = pytest.mark.db


def test_recover_idles_top_level_and_interrupts_children():
    make_project("proj-1")
    parent = make_session(sid="parent-1")
    child = make_session(sid="child-1", parent_id=parent, role="reviewer")
    session_rows.update(parent, status=SessionStatus.TOOL_USE.value)
    session_rows.update(child, status=SessionStatus.STREAMING.value)

    assert recover_in_flight_sessions() == 2
    assert session_rows.fetch_one(parent).status == SessionStatus.IDLE.value
    assert session_rows.fetch_one(child).status == SessionStatus.INTERRUPTED.value
    assert session_rows.fetch_one(parent).resume_pending is True
    assert session_rows.fetch_one(child).resume_pending is False


def test_recover_ignores_settled_sessions():
    make_project("proj-1")
    idle = make_session(sid="s-idle")
    concluded = make_session(sid="s-done")
    interrupted = make_session(sid="s-int", parent_id=idle)
    session_rows.update(concluded, status=SessionStatus.CONCLUDED.value)
    session_rows.update(interrupted, status=SessionStatus.INTERRUPTED.value)

    assert recover_in_flight_sessions() == 0
    assert session_rows.fetch_one(idle).status == SessionStatus.IDLE.value
    assert session_rows.fetch_one(concluded).status == SessionStatus.CONCLUDED.value
    assert session_rows.fetch_one(interrupted).status == SessionStatus.INTERRUPTED.value


def test_recover_covers_every_in_flight_status():
    make_project("proj-1")
    statuses = [
        SessionStatus.THINKING,
        SessionStatus.STREAMING,
        SessionStatus.TOOL_USE,
        SessionStatus.TRUNCATING,
        SessionStatus.AWAITING_APPROVAL,
    ]
    for i, status in enumerate(statuses):
        session_rows.update(make_session(sid=f"s-{i}"), status=status.value)

    assert recover_in_flight_sessions() == len(statuses)
    for i in range(len(statuses)):
        assert session_rows.fetch_one(f"s-{i}").status == SessionStatus.IDLE.value


def test_recover_skips_resume_for_cli_sessions():
    make_project("proj-1")
    cli = make_session(sid="cli-1", origin="cli")
    session_rows.update(cli, status=SessionStatus.STREAMING.value)

    assert recover_in_flight_sessions() == 1
    assert session_rows.fetch_one(cli).status == SessionStatus.IDLE.value
    assert session_rows.fetch_one(cli).resume_pending is False


def test_recover_interrupts_idle_and_provisioning_review_question_children():
    make_project("proj-1")
    parent = make_session(sid="rq-parent")
    rq_idle = make_session(
        sid="rq-idle", parent_id=parent, origin=REVIEW_QUESTION_ORIGIN
    )
    rq_seeding = make_session(
        sid="rq-seed", parent_id=parent, origin=REVIEW_QUESTION_ORIGIN
    )
    session_rows.update(
        rq_idle, status=SessionStatus.IDLE.value, workspace_branch="main-rq-idle"
    )
    session_rows.update(
        rq_seeding,
        status=SessionStatus.THINKING.value,
        workspace_status="seeding",
        workspace_branch="main-rq-seed",
    )

    assert recover_in_flight_sessions() == 2
    for sid in (rq_idle, rq_seeding):
        row = session_rows.fetch_one(sid)
        assert row.status == SessionStatus.INTERRUPTED.value
        assert row.workspace_status is None
        assert row.workspace_branch is None
    assert recover_stranded_workspaces() == 0

