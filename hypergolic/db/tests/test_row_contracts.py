from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import NoResultFound

from hypergolic.artifacts import artifact_rows
from hypergolic.db import audit_rows
from hypergolic.db.engine import get_db
from hypergolic.db.models import (
    DBArtifact,
    DBMessage,
    DBSessionWorkflow,
    DBToolApproval,
    DBToolInvocation,
)
from hypergolic.invocations import invocation_rows
from hypergolic.messages import message_rows
from hypergolic.sessions import session_rows
from hypergolic.skills import activation_rows
from hypergolic.workflows import workflow_rows
from tests.conftest import make_message, make_session


@pytest.fixture(params=[pytest.param("db", marks=pytest.mark.db), "memory"])
def backend(request):
    return request.param


async def test_session_rows(backend):
    make_session(sid="p", project_id="proj")
    make_session(sid="c1", project_id="proj", parent_id="p")
    make_session(sid="c2", project_id="proj", parent_id="p")

    assert session_rows.fetch("nope") is None
    with pytest.raises(NoResultFound):
        session_rows.fetch_one("nope")
    assert session_rows.fetch_one("p").project_id == "proj"
    assert {r.id for r in session_rows.find(parent_id="p")} == {"c1", "c2"}
    assert {r.id for r in await session_rows.afind(parent_id="p")} == {"c1", "c2"}

    session_rows.update("c1", status="concluded", description="d")
    await session_rows.aupdate("c2", conclusion_rating=5)
    session_rows.update("nope", status="concluded")
    assert await session_rows.atransition("p", "idle", status="thinking")
    assert not await session_rows.atransition("p", "idle", status="concluded")
    assert session_rows.fetch_one("p").status == "thinking"
    c1, c2 = session_rows.fetch_one("c1"), await session_rows.afetch("c2")
    assert (c1.status, c1.description) == ("concluded", "d")
    assert c2 is not None and c2.conclusion_rating == 5

    assert session_rows.fetch_prompt_blocks("c1") is None
    blocks = [{"source": "base", "text": "hello"}]
    await session_rows.aupdate("c1", prompt_blocks=blocks)
    assert session_rows.fetch_prompt_blocks("c1") == blocks
    assert await session_rows.afetch_prompt_blocks("c1") == blocks
    assert session_rows.fetch_prompt_blocks("nope") is None

    session_rows.update("c1", resume_pending=True)
    assert [r.id for r in session_rows.claim_resume_flags()] == ["c1"]
    assert session_rows.claim_resume_flags() == []
    assert session_rows.fetch_one("c1").resume_pending is False

    make_session(sid="g", project_id="proj", parent_id="c1")
    session_rows.delete("p")
    assert [session_rows.fetch(s) for s in ("p", "c1", "c2", "g")] == [None] * 4


async def test_message_rows_sequence_and_truncation(backend):
    make_session(sid="s", project_id="proj")
    make_session(sid="other", project_id="proj")
    message_rows.insert(
        DBMessage(session_id="s", role="user", content=[{"type": "text", "text": "a"}]),
        DBMessage(session_id="s", role="assistant", content=[{"type": "text", "text": "b"}]),
        DBMessage(session_id="other", role="user", content=[]),
    )
    await message_rows.ainsert(DBMessage(session_id="s", role="user", content=[], sequence=7))
    await message_rows.ainsert(DBMessage(session_id="s", role="user", content=[]))

    rows = message_rows.for_session("s")
    assert [r.sequence for r in rows] == [1, 2, 7, 8]
    assert [r.role for r in rows[:2]] == ["user", "assistant"]
    assert not any(r.truncated for r in rows)

    last, last_reply = message_rows.last("s"), message_rows.last("s", role="assistant")
    assert (last and last.sequence, last_reply and last_reply.sequence) == (8, 2)

    _first, second, *_ = rows
    message_rows.splice("s", [second.id], DBMessage(session_id="s", role="user", content=[], sequence=7))
    assert [(r.sequence, r.truncated) for r in message_rows.for_session("s")] == [
        (1, False), (2, True), (7, False), (8, False), (9, False)]
    assert message_rows.last("s", role="assistant") is None

    message_rows.truncate("s")
    assert all(r.truncated for r in message_rows.for_session("s"))
    assert not any(r.truncated for r in message_rows.for_session("other"))


async def test_workflow_rows(backend):
    make_session(sid="s", project_id="proj")
    assert workflow_rows.active("s") is None
    await workflow_rows.start("s", "wf", "a")
    await workflow_rows.move("s", "b")
    assert workflow_rows.active("s") == ("wf", "b")
    await workflow_rows.end("s")
    assert workflow_rows.active("s") is None
    await workflow_rows.start("s", "wf2", "x")
    assert workflow_rows.active("s") == ("wf2", "x")
    assert await workflow_rows.aactive("s") == ("wf2", "x")


async def test_artifact_rows(backend):
    make_session(sid="s", project_id="proj")
    for i, outcome in enumerate(["ok", "fail", "ok"]):
        await artifact_rows.add(DBArtifact(
            session_id="s", workflow_id="wf", state_id=f"st{i}", outcome=outcome,
            artifact_id=f"a{i}", content={"i": i},
            created_at=datetime(2025, 1, 1, 0, 0, i, tzinfo=UTC),
        ))

    assert [r.artifact_id for r in artifact_rows.find(session_id="s")] == ["a0", "a1", "a2"]
    assert [r.artifact_id for r in artifact_rows.find(outcome="ok", newest_first=True)] == ["a2", "a0"]
    assert [r.artifact_id for r in artifact_rows.find(newest_first=True, offset=1, limit=1)] == ["a1"]
    first = artifact_rows.find(artifact_id="a0")[0]
    got = artifact_rows.get(first.id)
    assert got is not None and got.content == {"i": 0}
    assert artifact_rows.get("nope") is None


async def test_activation_rows(backend):
    make_session(sid="s", project_id="proj")
    for skill in ["git", "css", "git"]:
        await activation_rows.record("s", skill, f"t-{skill}")
    assert activation_rows.skill_ids("s") == ["git", "css"]
    assert activation_rows.skill_ids("other") == []
    assert activation_rows.loaded_by("s", {"t-css"}) == ["css"]


async def test_a_truncated_activation_result_unloads_its_skill(backend):
    make_session(sid="s", project_id="proj")
    await activation_rows.record("s", "git", "t1")
    await activation_rows.record("s", "css", None)
    make_message("s", role="user", content=[{"type": "tool_result", "tool_use_id": "t1", "content": "git"}])
    message_rows.truncate("s")
    assert activation_rows.skill_ids("s") == ["css"]
    assert await activation_rows.askill_ids("s") == ["css"]

    await activation_rows.record("s", "git", "t2")
    assert activation_rows.skill_ids("s") == ["git", "css"]

    await activation_rows.record("s", "sql", "t3")
    make_message("s", role="user", content=[{"type": "text", "text": "has\x00nul"}, {"type": "tool_result", "tool_use_id": "t2", "content": "git\x00ok"}])
    m3 = make_message("s", role="user", content=[{"type": "tool_result", "tool_use_id": "t3", "content": "sql\x00nul"}])
    message_rows.splice("s", [m3], DBMessage(session_id="s", role="user", content=[], sequence=99))
    assert activation_rows.skill_ids("s") == ["git", "css"]
    assert activation_rows.loaded_by("s", {"t2", "t3"}) == ["git"]

    message_rows.truncate("s")
    assert activation_rows.skill_ids("s") == ["css"]


@pytest.mark.db
async def test_workflow_end_keeps_the_row_soft_deleted():
    make_session(sid="s", project_id="proj")
    await workflow_rows.start("s", "wf", "a")
    await workflow_rows.end("s")
    with get_db() as db:
        [row] = db.scalars(select(DBSessionWorkflow).where(DBSessionWorkflow.session_id == "s")).all()
        assert row.deleted_at is not None


async def test_invocation_rows_nest_under_their_cmd(backend):
    make_session(sid="s", project_id="proj")
    make_session(sid="other", project_id="proj")
    at = datetime(2025, 1, 1, tzinfo=UTC)
    cmd = DBToolInvocation(
        id="cmd-1", session_id="s", tool_use_id="toolu_1", tool_name="cmd",
        params={"command": "gh pr list"}, status="running", started_at=at,
    )
    await invocation_rows.ainsert(cmd)
    for i, name in enumerate(["gh", "mcp"]):
        invocation_rows.insert(DBToolInvocation(
            id=f"n{i}", session_id="s", parent_id="cmd-1", tool_name=name,
            params={}, status="running", started_at=at.replace(second=i + 1),
        ))
    invocation_rows.insert(DBToolInvocation(
        id="orphan", session_id="s", tool_name="gh", params={}, status="ok", started_at=at,
    ))
    await invocation_rows.aupdate_row("n0", status="ok", exit_code=0, stdout="hi\n", stdout_size=3)
    audit_rows.insert(DBToolApproval(
        id="a1", session_id="s", invocation_id="n1", request_id="r1",
        decided_by="policy", approved=False, denial_reason="no writes",
    ))

    nested = invocation_rows.nested("s")
    assert [(t, r.id, d, why) for t, r, d, why in nested] == [
        ("toolu_1", "n0", None, None), ("toolu_1", "n1", "policy", "no writes"),
    ]
    assert (nested[0][1].status, nested[0][1].exit_code, nested[0][1].stdout) == ("ok", 0, "hi\n")
    assert invocation_rows.nested("other") == []
    assert [r.id for _, r, _, _ in invocation_rows.nested("s", ["toolu_1"])] == ["n0", "n1"]
    assert invocation_rows.nested("s", ["toolu_other"]) == []
