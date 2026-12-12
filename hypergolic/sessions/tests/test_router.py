from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.config.models import DEFAULT_MODELS, Model, Pricing
from hypergolic.db.engine import get_db
from hypergolic.db.models import DBSessionWorkflow, DBToolInvocation
from hypergolic.harness.app.core import App
from hypergolic.harness.app.state import set_app
from hypergolic.harness.primitives.bundles import OutputSchema, Workflow, WorkflowState
from hypergolic.prompts.builder import PromptBlock
from hypergolic.sessions.description.store import save_description
from hypergolic.sessions.schemas import SkillInfo, ToolInfo
from hypergolic.sessions.usage import SessionUsage, set_session_usage
from hypergolic.skills import activation_rows
from tests._factories import build_session
from tests.conftest import make_message, make_project, make_session


@pytest.fixture
def sid():
    make_project("p1", "P1", "/tmp/p1")
    return make_session(sid="s1", project_id="p1")


def _make_workflow(wf_id, name, state_id, state_name):
    return Workflow(
        id=wf_id,
        name=name,
        description="desc",
        prompt_path=None,
        initial_state=state_id,
        states=[
            WorkflowState(
                id=state_id,
                name=state_name,
                prompt_path=None,
                output_schemas=[
                    OutputSchema(outcome="done", next_state=None, schema={}),
                ],
            ),
        ],
    )


def _tool_info(tool_id: str = "test-tool"):
    return ToolInfo(
        id=tool_id, name="Test Tool", description="A tool",
        reason="role", requires_approval=False, token_estimate=10,
    )


@contextmanager
def _context_patches(skills):
    with (
        patch("hypergolic.sessions.routes.context.command_tool_infos", return_value=[_tool_info()]),
        patch("hypergolic.sessions.routes.context.resolve_session_skills", return_value=skills),
        patch("hypergolic.sessions.routes.context.get_enabled_servers", return_value=[]),
        patch("hypergolic.sessions.routes.context.build_prompt_blocks", new=AsyncMock(return_value=[
            PromptBlock(source="base", text="Hello " * 100),
        ])),
    ):
        yield


@pytest.mark.db
def test_list_sessions_counts_messages_and_filters_by_project(api_client):
    make_project("p1", "P1", "/tmp/p1")
    make_project("p2", "P2", "/tmp/p2")
    make_session(project_id="p1", sid="s1")
    make_session(project_id="p2", sid="s2")
    make_message("s1", role="user", text="hi")
    make_message("s1", role="assistant", text="hello")
    save_description("s1", "Fix the bug")

    by_id = {s["id"]: s for s in api_client.get("/api/sessions").json()}
    assert (by_id["s1"]["message_count"], by_id["s1"]["description"]) == (2, "Fix the bug")
    assert by_id["s1"]["project_name"] == "P1"
    assert (by_id["s2"]["message_count"], by_id["s2"]["description"]) == (0, None)
    assert [s["id"] for s in api_client.get("/api/sessions", params={"project_id": "p1"}).json()] == ["s1"]
    assert api_client.get("/api/sessions", params={"project_id": "p3"}).json() == []


@pytest.mark.db
def test_list_sessions_with_workflow(api_client):
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(project_id="p1", sid="s1")
    with get_db() as db:
        db.add(DBSessionWorkflow(
            session_id=sid,
            workflow_id="wf-test",
            current_state_id="state-a",
            deleted_at=None,
        ))

    mock_wf = _make_workflow("wf-test", "Test Workflow", "state-a", "Alpha State")
    with patch("hypergolic.sessions.routes.listing.get_workflow", return_value=mock_wf):
        resp = api_client.get("/api/sessions")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    s = data[0]
    assert s["workflow_id"] == "wf-test"
    assert s["workflow_name"] == "Test Workflow"
    assert s["workflow_state_name"] == "Alpha State"


def test_create_session(api_client):
    make_project("proj-1", "TestProject", "/tmp/p")
    seed_project = "proj-1"

    def create(**kw):
        make_session(
            sid="s-new", project_id=kw["project_id"], base_branch=kw["base_branch"],
            effort=kw.get("effort"),
        )
        return build_session("s-new", project_id=kw["project_id"], effort=kw.get("effort"))

    with (
        patch("hypergolic.sessions.routes.lifecycle.create_session", side_effect=create) as created,
        patch("hypergolic.sessions.routes.lifecycle.get_session_workflow", return_value=None),
    ):
        resp = api_client.post("/api/sessions", json={
            "project_id": seed_project,
            "model": "sonnet",
            "effort": "high",
            "role": "generalist",
            "base_branch": "main",
        })
    created.assert_called_once_with(
        project_id="proj-1", base_branch="main", model="sonnet", role="generalist", effort="high",
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["project_id"] == seed_project
    assert data["project_name"] == "TestProject"
    assert data["role"] == "generalist"
    assert data["model"] == "sonnet"
    assert data["effort"] == "high"
    assert data["message_count"] == 0
    assert data["base_branch"] == "main"


def test_patch_session_effort_updates_and_broadcasts(api_client, sid):
    hub_send = AsyncMock(return_value=1)
    with patch("hypergolic.sessions.routes.lifecycle.get_hub") as mock_hub:
        mock_hub.return_value.send = hub_send
        resp = api_client.patch(f"/api/sessions/{sid}", json={"effort": "low"})

    assert resp.status_code == 200
    assert resp.json()["effort"] == "low"
    hub_send.assert_awaited_once_with({
        "type": "session_effort_update",
        "role": "system",
        "session_id": sid,
        "content": [{"effort": "low"}],
    })

    noop = api_client.patch(f"/api/sessions/{sid}", json={})
    assert noop.status_code == 200
    assert noop.json()["effort"] == "low"

    reset = api_client.patch(f"/api/sessions/{sid}", json={"effort": None})
    assert reset.status_code == 200
    assert reset.json()["effort"] is None

    assert api_client.patch("/api/sessions/missing", json={"effort": "low"}).status_code == 404

    pricing = Pricing(input=1.0, output=1.0, cache_write=1.0, cache_read=1.0)
    plain = Model(key="plain", label="Plain", id="m", pricing=pricing, adaptive_thinking=False)
    set_app(App(models=[*DEFAULT_MODELS, plain]))
    plain_sid = make_session(sid="s-plain", project_id="p1", model="plain")
    bad = api_client.patch(f"/api/sessions/{plain_sid}", json={"effort": "low"})
    assert bad.status_code == 400
    assert "does not support effort" in bad.json()["detail"]


def test_list_roles(api_client):
    set_app(App(default_role="reviewer"))
    set_session_usage(SessionUsage(roles={"worker": 5, "generalist": 2}))
    mock_roles = [
        {"id": "generalist", "name": "Generalist", "source": "harness"},
        {"id": "worker", "name": "Worker", "source": "harness"},
        {"id": "researcher", "name": "Researcher", "source": "harness"},
        {"id": "reviewer", "name": "Reviewer", "source": "harness"},
    ]
    with patch("hypergolic.sessions.routes.lifecycle.resolve_roles", return_value=mock_roles):
        resp = api_client.get("/api/sessions/roles")

    assert resp.status_code == 200
    data = resp.json()
    assert [r["id"] for r in data] == ["reviewer", "worker", "generalist", "researcher"]


def test_get_messages(api_client, sid):
    make_message(sid, role="user", text="first")
    make_message(sid, role="assistant", text="second")

    with patch("hypergolic.sessions.routes.transcript._build_tool_display_names", return_value={}):
        resp = api_client.get(f"/api/sessions/{sid}/messages")

    assert resp.status_code == 200
    msgs = resp.json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["content"][0] == {"type": "text", "text": "first"}


def test_get_messages_nests_brokered_invocations_in_their_cmd_result(api_client, sid, invocation_rows):
    at = datetime(2025, 1, 1, tzinfo=UTC)
    invocation_rows.insert(DBToolInvocation(
        id="cmd", session_id=sid, tool_use_id="toolu_1", tool_name="cmd",
        params={"command": "gh pr list"}, status="ok", started_at=at,
    ))
    invocation_rows.insert(DBToolInvocation(
        id="gh", session_id=sid, parent_id="cmd", tool_name="gh", params={"argv": ["pr", "list"]},
        status="ok", exit_code=0, started_at=at, finished_at=at, stdout="#1\n", stdout_size=3,
    ))
    make_message(sid, role="user", content=[
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": [{"type": "text", "text": "#1"}]},
        {"type": "tool_result", "tool_use_id": "toolu_2", "content": []},
    ])

    with patch("hypergolic.sessions.routes.transcript._build_tool_display_names", return_value={}):
        [msg] = api_client.get(f"/api/sessions/{sid}/messages").json()

    first, second = msg["content"]
    [inv] = first["invocations"]
    assert (inv["id"], inv["tool_name"], inv["status"], inv["stdout"]) == ("gh", "gh", "ok", "#1\n")
    assert inv["parent_tool_use_id"] == "toolu_1"
    assert "invocations" not in second


def test_get_messages_with_tool_display_names(api_client, sid):
    make_message(sid, role="user", text="hi")

    resp = api_client.get(f"/api/sessions/{sid}/messages")

    assert resp.status_code == 200
    assert len(resp.json()) == 1


def test_get_context(api_client, sid):
    with _context_patches([
        SkillInfo(id="sk1", name="Skill 1", description="d", source="harness"),
    ]):
        resp = api_client.get(f"/api/sessions/{sid}/context")

    assert resp.status_code == 200
    data = resp.json()
    assert data["tools_count"] == 1
    assert data["tools_token_estimate"] > 0
    assert data["tools"][0]["id"] == "test-tool"
    assert data["skills_summary"]["total"] == 1
    assert data["skills_summary"]["activated"] == []
    assert data["mcp_enabled"] == []
    assert data["prompt_token_estimate"] > 0


async def test_get_context_reports_activated_skills(api_client, sid):
    await activation_rows.record(sid, "git", None)
    with _context_patches([]):
        resp = api_client.get(f"/api/sessions/{sid}/context")
    assert resp.json()["skills_summary"]["activated"] == ["git"]


def test_get_prompt(api_client, sid):
    mock_blocks = [
        PromptBlock(source="Base prompt", text="You are helpful"),
        PromptBlock(source="Session context", text="Session info here"),
    ]
    with patch(
        "hypergolic.sessions.routes.context.build_prompt_blocks",
        new=AsyncMock(return_value=mock_blocks),
    ):
        resp = api_client.get(f"/api/sessions/{sid}/prompt")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert data[0]["source"] == "Base prompt"
    assert data[0]["content"] == "You are helpful"
    assert data[0]["token_estimate"] == len("You are helpful") // 4


def test_get_session_workflows(api_client, sid):
    mock_wf = _make_workflow("wf-1", "Test Workflow", "s1", "Start")
    with patch("hypergolic.sessions.routes.context.resolve_workflows_for_session", return_value=[mock_wf]):
        resp = api_client.get(f"/api/sessions/{sid}/workflows")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["id"] == "wf-1"
    assert data[0]["name"] == "Test Workflow"
    assert data[0]["initial_state"] == "s1"
    assert len(data[0]["states"]) == 1
    assert data[0]["states"][0]["id"] == "s1"


def test_get_session_skills(api_client, sid):
    mock_skills = [
        SkillInfo(id="sk1", name="Alpha", description="First", source="harness"),
        SkillInfo(id="sk2", name="Beta", description="Second", source="harness"),
    ]

    with patch("hypergolic.sessions.routes.context.resolve_session_skills", return_value=mock_skills):
        resp = api_client.get(f"/api/sessions/{sid}/skills")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert {s["id"] for s in data} == {"sk1", "sk2"}
