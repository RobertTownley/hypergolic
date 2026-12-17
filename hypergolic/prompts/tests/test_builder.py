from unittest.mock import patch

import pytest

from hypergolic.config.models import Model, Pricing
from hypergolic.contrib.tools.land import LandTool
from hypergolic.harness.app.core import App
from hypergolic.harness.app.state import set_app
from hypergolic.harness.primitives.bundles import Role, Workflow, WorkflowState
from hypergolic.harness.project import Project
from hypergolic.prompts.blocks import to_system_blocks, to_text_blocks
from hypergolic.prompts.builder import (
    PromptBlock,
    _build_workflow_prompt_blocks,
    _session_context_block,
    build_prompt_blocks,
    frozen_prompt_blocks,
    live_prompt_blocks,
)
from hypergolic.prompts.store import load_prompt_blocks, save_prompt_blocks
from hypergolic.sandbox.model.containers import Container, HostMount, Port
from hypergolic.sandbox.model.egress import Egress
from hypergolic.sandbox.model.sandbox import ProjectSandbox
from hypergolic.schemas import Session
from tests._factories import build_session
from tests.conftest import make_session


def _session(
    sid: str = "s-1",
    project_id: str = "p-1",
    role: str = "generalist",
    dispatch_prompt: str | None = None,
    parent_id: str | None = None,
) -> Session:
    return build_session(
        sid=sid,
        project_id=project_id,
        project_path="/tmp/base",
        role=role,
        dispatch_prompt=dispatch_prompt,
        parent_id=parent_id,
        workspace_path="/tmp/wt/main-s-1",
        workspace_branch="main-s-1",
        base_branch="main",
    )


def _app(
    *, roles: list[Role] | None = None, project: Project | None = None, models: list[Model] | None = None,
) -> App:
    app = App() if models is None else App(models=models, default_model=models[0].key, utility_model=models[0].key)
    if roles is None:
        roles = [Role(id="generalist", name="Generalist", prompt="You are Hypergolic.")]
    for role in roles:
        app.register_role(role)
    app.register_project(
        project or Project(id="p-1", name="P", description="d", git_root="/tmp/p")
    )
    set_app(app)
    return app


async def _blocks(session: Session | None = None) -> list[PromptBlock]:
    with patch("hypergolic.prompts.builder.get_session_workflow", return_value=None):
        return await build_prompt_blocks(session or _session())


def _build_session_context(session: Session) -> str:
    block = _session_context_block(session)
    return block.text if block else ""


def _sources(blocks: list[PromptBlock]) -> list[str]:
    return [b.source for b in blocks]


def test_prompt_block_to_text_block():
    block = PromptBlock(source="test", text="hello world")
    assert block.to_text_block() == {"type": "text", "text": "hello world\n\n"}


@pytest.mark.parametrize(
    "worker_role, session_role, expect_role_block",
    [
        (Role(id="worker", name="Worker", prompt="Worker prompt"), "worker", True),
        (Role(id="worker", name="Worker"), "worker", False),
        (None, "nonexistent-role", False),
    ],
)
async def test_build_prompt_blocks_role_block(worker_role, session_role, expect_role_block):
    roles = [Role(id="generalist", name="Generalist", prompt="Base")]
    if worker_role:
        roles.append(worker_role)
    _app(roles=roles)

    blocks = await _blocks(_session(role=session_role))
    has_role_block = any("Role prompt" in s for s in _sources(blocks))
    assert has_role_block is expect_role_block


def _prompted_model(**kwargs) -> Model:
    pricing = Pricing(input=1.0, output=1.0, cache_write=1.0, cache_read=1.0)
    return Model(key="sonnet", label="Sonnet", id="s-1", pricing=pricing, **kwargs)


def _worker_roles() -> list[Role]:
    return [
        Role(id="generalist", name="Generalist", prompt="Base"),
        Role(id="worker", name="Worker", prompt="Worker prompt"),
    ]


async def test_build_prompt_blocks_model_prompt_follows_role_block():
    _app(roles=_worker_roles(), models=[_prompted_model(prompt="Be terse.")],
         project=Project(id="p-1", name="P", description="d", git_root="/tmp", prompt="Proj"))
    blocks = await _blocks(_session(role="worker"))
    sources = _sources(blocks)
    i = sources.index("Model prompt")
    assert sources[i - 1] == "Role prompt (worker)"
    assert sources[i + 1] == "User-project guidance"
    assert blocks[i].text == "Be terse."


async def test_build_prompt_blocks_model_prompt_path(tmp_path):
    path = tmp_path / "model.md"
    path.write_text("From a file.")
    _app(models=[_prompted_model(prompt_path=str(path))])
    blocks = await _blocks(_session())
    assert next(b for b in blocks if b.source == "Model prompt").text == "From a file."


async def test_build_prompt_blocks_omits_unset_model_prompt():
    _app(models=[_prompted_model()])
    assert "Model prompt" not in _sources(await _blocks(_session()))


async def test_build_prompt_blocks_tolerates_unknown_model_key():
    _app()
    session = _session().model_copy(update={"model": "retired"})
    assert "Model prompt" not in _sources(await _blocks(session))


@pytest.mark.parametrize("project_prompt", ["Project-level prompt", None])
async def test_build_prompt_blocks_project_prompt(project_prompt):
    _app(
        roles=[Role(id="generalist", name="Generalist", prompt="Base")],
        project=Project(id="p-1", name="P", description="d", git_root="/tmp", prompt=project_prompt),
    )
    sources = _sources(await _blocks())
    assert ("User-project guidance" in sources) is (project_prompt is not None)


async def test_build_prompt_blocks_dispatch_prompt():
    _app()
    blocks = await _blocks(_session(dispatch_prompt="You are a worker"))
    assert "Dispatch context" in _sources(blocks)
    assert "You are a worker" in next(b for b in blocks if b.source == "Dispatch context").text

    assert "Dispatch context" not in _sources(await _blocks())


async def test_build_prompt_blocks_tells_only_a_dispatched_child_to_conclude():
    _app()
    blocks = await _blocks(_session(dispatch_prompt="You are a worker", parent_id="parent"))
    assert "Conclude instruction" in _sources(blocks)
    assert "Conclude instruction" not in _sources(await _blocks())


@pytest.mark.parametrize("lands", [True, False])
async def test_dispatch_context_lands_only_for_roles_with_land(lands):
    _app(roles=[Role(id="generalist", name="Generalist", prompt="Base"),
                Role(id="worker", name="Worker", prompt="W", tools=[LandTool] if lands else [])])
    with (
        patch("hypergolic.prompts.builder.visible_base", return_value="feature-x"),
        patch("hypergolic.prompts.builder.harness_base_branch", return_value="main"),
    ):
        blocks = await _blocks(_session(role="worker", dispatch_prompt="Rules\n", parent_id="parent"))
    text = next(b for b in blocks if b.source == "Dispatch context").text
    assert ("git push origin HEAD:feature-x` in /app, `HEAD:main` in /harness" in text) is lands


async def test_conclude_instruction_lists_the_role_conclusion_schema():
    _app()
    blocks = await _blocks(_session(dispatch_prompt="Rules", parent_id="parent"))
    text = next(b for b in blocks if b.source == "Conclude instruction").text
    assert "conclude @-" in text
    assert "`status: success`" in text


def _workflow_blocks(wf, state_id: str = "st-1") -> list[PromptBlock]:
    lookup = ("wf-1", state_id) if wf else None
    with (
        patch("hypergolic.prompts.builder.get_session_workflow", return_value=lookup),
        patch("hypergolic.prompts.builder.get_workflow", return_value=wf),
    ):
        return _build_workflow_prompt_blocks(_session())


def test_build_workflow_prompt_blocks_no_active_workflow():
    _app()
    assert _workflow_blocks(None) == []


async def test_activating_a_skill_leaves_the_prompt_unchanged():
    from hypergolic.skills import activation_rows

    _app()
    make_session(project_id="p-1", sid="s-1")
    before = await live_prompt_blocks(_session())
    await activation_rows.record("s-1", "git", None)

    assert await live_prompt_blocks(_session()) == before


def test_build_workflow_prompt_blocks_workflow_not_found():
    _app()
    with (
        patch("hypergolic.prompts.builder.get_session_workflow", return_value=("wf-x", "st-1")),
        patch("hypergolic.prompts.builder.get_workflow", return_value=None),
    ):
        blocks = _build_workflow_prompt_blocks(_session())
    assert blocks == []


@pytest.mark.parametrize("wf_prompt", ["Workflow prompt content", None])
def test_build_workflow_prompt_blocks_workflow_and_state_prompts(wf_prompt):
    _app()
    wf = Workflow(
        id="wf-1",
        name="Test WF",
        description="d",
        initial_state="st-1",
        prompt=wf_prompt,
        states=[WorkflowState(id="st-1", name="State One", prompt="state prompt")],
    )
    sources = _sources(_workflow_blocks(wf))
    assert any("Workflow: Test WF" in s for s in sources) is (wf_prompt is not None)
    assert any("Workflow State: State One" in s for s in sources)


def test_build_workflow_prompt_blocks_state_not_found_in_workflow():
    _app()
    wf = Workflow(
        id="wf-1",
        name="WF",
        description="d",
        initial_state="st-1",
        states=[WorkflowState(id="st-1", name="S", prompt="p")],
    )
    assert isinstance(_workflow_blocks(wf, state_id="st-missing"), list)


async def test_prompt_blocks_render_as_text_blocks():
    _app()
    with patch("hypergolic.prompts.builder.get_session_workflow", return_value=None):
        result = to_text_blocks(await build_prompt_blocks(_session()))
    assert isinstance(result, list)
    assert all(b["type"] == "text" for b in result)
    assert len(result) >= 1


def _sandbox_app(sandbox, *, pid: str = "acme") -> None:
    project = Project(id=pid, name="Acme App", description="d", git_root=f"/tmp/{pid}")
    project.configure_sandbox(sandbox)
    _app(project=project)


def test_sandbox_context_multi_container():
    _sandbox_app(ProjectSandbox(
        id="acme-sandbox",
        containers=[
            Container(id="api", image="python:3.12", expose=[Port(container=8000, name="api")]),
            Container(id="frontend", image="node:22"),
        ],
        egress=Egress.Allow(["https://pypi.org"]),
    ))
    session = build_session(sid="s-sb", project_id="acme", project_path="/tmp/acme")

    ctx = _build_session_context(session)

    assert "Sandbox acme-sandbox: containers api, frontend" in ctx
    assert "egress limited to pypi.org" in ctx
    assert "/shared" not in ctx
    assert "Workspace at /app is one shared tree across containers" in ctx


def test_sandbox_context_scopes_shared_workspace_to_mounted_containers():
    _sandbox_app(ProjectSandbox(
        id="acme-sandbox",
        containers=[
            Container(id="api", image="python:3.12"),
            Container(id="worker", image="python:3.12"),
            Container(id="db", image="postgres:17", skip_workspace_mount=True),
        ],
    ))
    session = build_session(sid="s-sb", project_id="acme", project_path="/tmp/acme")

    ctx = _build_session_context(session)

    assert "Workspace at /app is one shared tree across containers (api, worker)" in ctx


def test_sandbox_context_single_container():
    _sandbox_app(ProjectSandbox(
        id="acme-sandbox", containers=[Container(id="dev", image="python:3.12")]
    ))
    session = build_session(sid="s-one", project_id="acme", project_path="/tmp/acme")

    ctx = _build_session_context(session)

    assert "Sandbox acme-sandbox: container dev" in ctx
    assert "/app" not in ctx
    assert "all containers" not in ctx


def test_sandbox_context_renders_host_mounts():
    _sandbox_app(ProjectSandbox(
        id="acme-sandbox",
        containers=[
            Container(
                id="api",
                image="python:3.12",
                host_mounts=[HostMount(source="~/acme", target="/acme")],
            ),
            Container(
                id="frontend",
                image="node:22",
                host_mounts=[HostMount(source="/opt/data", target="/data", read_only=False)],
            ),
        ],
    ))
    session = build_session(sid="s-hm", project_id="acme", project_path="/tmp/acme")

    ctx = _build_session_context(session)

    assert "host ~/acme ro /acme (api)" in ctx
    assert "host /opt/data rw /data (frontend)" in ctx


def test_sandbox_context_default_when_unconfigured():
    _app()
    session = build_session(sid="s-default", project_path="/tmp/p")
    ctx = _build_session_context(session)
    assert "Sandbox default:" in ctx
    assert "egress deny all" in ctx


def test_sandbox_context_absent_when_project_opts_out():
    _sandbox_app(None, pid="p-1")
    session = build_session(sid="s-nosb", project_path="/tmp/x")
    ctx = _build_session_context(session)
    assert "Sandbox" not in ctx


def _project(prompt: str) -> Project:
    return Project(id="p-1", name="P", description="d", git_root="/tmp/p", prompt=prompt)


async def test_frozen_prompt_blocks_freeze_on_first_turn():
    _app(project=_project("v1"))
    sid = make_session(project_id="p-1")
    session = _session(sid=sid)

    frozen = await frozen_prompt_blocks(session, persist=True)
    assert load_prompt_blocks(sid) == frozen
    assert "v1" in _text(frozen, "User-project guidance")

    _app(project=_project("v2"))
    assert await frozen_prompt_blocks(session, persist=True) == frozen
    unfrozen = await frozen_prompt_blocks(_session(sid=make_session()), persist=False)
    assert "v2" in _text(unfrozen, "User-project guidance")


async def test_build_prompt_blocks_serves_stored_blocks_and_never_freezes():
    _app(project=_project("v1"))
    sid = make_session(project_id="p-1")
    save_prompt_blocks(sid, [PromptBlock(source="Base prompt", text="stored")])

    blocks = await _blocks(_session(sid=sid))
    assert _text(blocks, "Base prompt") == "stored"
    assert "Live context" not in _sources(blocks)

    fresh = make_session(project_id="p-1")
    await _blocks(_session(sid=fresh))
    assert load_prompt_blocks(fresh) is None


def _text(blocks: list[PromptBlock], source: str) -> str:
    return next(b.text for b in blocks if b.source == source)


def test_to_system_blocks_pins_cache_control_on_shared_frozen_prefix():
    frozen = [
        PromptBlock(source="Base prompt", text="base"),
        PromptBlock(source="Session context", text="ctx"),
        PromptBlock(source="Dispatch context", text="task"),
        PromptBlock(source="Conclude instruction", text="conclude"),
    ]
    live = [PromptBlock(source="Workflow: W", text="wf")]

    child_blocks = to_system_blocks(frozen, live)
    assert [i for i, b in enumerate(child_blocks) if "cache_control" in b] == [1]
    assert child_blocks[1]["cache_control"] == {"type": "ephemeral"}

    root_blocks = to_system_blocks(frozen[:2], live)
    assert [i for i, b in enumerate(root_blocks) if "cache_control" in b] == [1]
    assert "cache_control" not in root_blocks[2]

    empty_tail = [
        PromptBlock(source="Base prompt", text="base"),
        PromptBlock(source="Session context", text="   "),
    ]
    assert [i for i, b in enumerate(to_system_blocks(empty_tail)) if "cache_control" in b] == [0]


def test_session_context_mentions_host_cmd_only_when_available():
    from hypergolic.contrib.tools.command import command_tool

    roles = [
        Role(id="generalist", name="Generalist", tools=[command_tool]),
        Role(id="worker", name="Worker"),
    ]
    _app(roles=roles)

    gen_ctx = _build_session_context(_session(role="generalist"))
    assert "Host commands: `host_cmd` (requires user approval; check `apropos` first)" in gen_ctx

    worker_ctx = _build_session_context(_session(role="worker"))
    assert "host_cmd" not in worker_ctx
