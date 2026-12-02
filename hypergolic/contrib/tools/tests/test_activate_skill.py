import pytest

from hypergolic.contrib.tools.activate_skill import (
    ActivateSkillInput,
    run_activate_skill,
)
from hypergolic.harness.app.core import App
from hypergolic.harness.app.state import set_app
from hypergolic.harness.primitives.bundles import Skill
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.harness.project import Project
from hypergolic.skills import activation_rows
from tests._factories import build_session
from tests.conftest import make_session
from tests.helpers.blocks import first_text


async def _noop_broadcast(event) -> None:  # pragma: no cover
    pass


@pytest.fixture
def ctx():
    child = Skill(id="css", name="CSS", description="Deep CSS conventions", prompt="css prompt")
    tool = Tool(id="lint_styles", name="Lint Styles", description="Lint the stylesheets")
    parent = Skill(
        id="frontend",
        name="Frontend",
        description="Frontend conventions",
        prompt="frontend prompt",
        tools=[tool],
        skills=[child],
    )
    app = App()
    app.register_skills([parent])
    app.register_project(Project(id="p1", name="P1", description="d", git_root="/tmp/t"))
    set_app(app)
    make_session(project_id="p1", sid="s1")
    session = build_session("s1", project_id="p1", project_path="/tmp/t")
    return ToolContext(session=session, broadcast=_noop_broadcast, tool_id="activate_skill")


async def test_activation_names_tools_and_subskills(ctx):
    result = await run_activate_skill(ActivateSkillInput(name="frontend"), ctx)
    text = first_text(result.content)
    assert "frontend prompt" in text
    assert "lint_styles" in text
    assert "css — Deep CSS conventions" in text
    assert "activate_skill" in text


async def test_a_subskill_loads_its_parent_first(ctx):
    result = await run_activate_skill(ActivateSkillInput(name="css"), ctx)
    assert not result.is_error
    text = first_text(result.content)
    assert text.index("frontend prompt") < text.index("css prompt")
    assert activation_rows.skill_ids("s1") == ["frontend", "css"]


async def test_an_activated_parent_is_not_reloaded(ctx):
    await run_activate_skill(ActivateSkillInput(name="frontend"), ctx)
    result = await run_activate_skill(ActivateSkillInput(name="css"), ctx)
    text = first_text(result.content)
    assert "css prompt" in text and "frontend prompt" not in text


async def test_a_deep_subskill_loads_every_unactivated_ancestor_outermost_first():
    leaf = Skill(id="grid", name="Grid", description="Grid layout", prompt="grid prompt")
    mid = Skill(id="css", name="CSS", description="CSS", prompt="css prompt", skills=[leaf])
    top = Skill(id="frontend", name="Frontend", description="FE", prompt="fe", skills=[mid])
    app = App()
    app.register_skills([top])
    app.register_project(Project(id="p1", name="P1", description="d", git_root="/tmp/t"))
    set_app(app)
    make_session(project_id="p1", sid="s2")
    session = build_session("s2", project_id="p1", project_path="/tmp/t")
    deep = ToolContext(session=session, broadcast=_noop_broadcast, tool_id="activate_skill")
    result = await run_activate_skill(ActivateSkillInput(name="grid"), deep)
    assert not result.is_error
    assert activation_rows.skill_ids("s2") == ["frontend", "css", "grid"]


async def test_unknown_skill_lists_only_reachable_skills(ctx):
    result = await run_activate_skill(ActivateSkillInput(name="nope"), ctx)
    assert result.is_error
    text = first_text(result.content)
    assert "frontend" in text and "css" not in text
    assert activation_rows.skill_ids("s1") == []


async def test_activation_is_recorded_once_per_skill_under_its_canonical_id(ctx):
    await run_activate_skill(ActivateSkillInput(name="Frontend"), ctx)
    await run_activate_skill(ActivateSkillInput(name="css"), ctx)
    await run_activate_skill(ActivateSkillInput(name="frontend"), ctx)
    assert activation_rows.skill_ids("s1") == ["frontend", "css"]


async def test_a_name_in_other_case_resolves(ctx):
    result = await run_activate_skill(ActivateSkillInput(name="Frontend"), ctx)
    assert "frontend prompt" in first_text(result.content)


def _two_parent_ctx(sid):
    shared = Skill(id="tokens", name="Tokens", description="Design tokens", prompt="tokens prompt")
    web = Skill(id="web", name="Web", description="Web", prompt="web prompt", skills=[shared])
    ios = Skill(id="ios", name="iOS", description="iOS", prompt="ios prompt", skills=[shared])
    app = App()
    app.register_skills([web, ios])
    app.register_project(Project(id="p1", name="P1", description="d", git_root="/tmp/t"))
    set_app(app)
    make_session(project_id="p1", sid=sid)
    session = build_session(sid, project_id="p1", project_path="/tmp/t")
    return ToolContext(session=session, broadcast=_noop_broadcast, tool_id="activate_skill")


async def test_a_subskill_with_an_active_second_parent_loads_no_ancestor():
    ctx = _two_parent_ctx("s3")
    await run_activate_skill(ActivateSkillInput(name="ios"), ctx)
    result = await run_activate_skill(ActivateSkillInput(name="tokens"), ctx)
    assert "ios prompt" not in first_text(result.content)
    assert activation_rows.skill_ids("s3") == ["ios", "tokens"]


async def test_a_subskill_with_no_active_parent_loads_its_first_parent():
    ctx = _two_parent_ctx("s4")
    await run_activate_skill(ActivateSkillInput(name="tokens"), ctx)
    assert activation_rows.skill_ids("s4") == ["web", "tokens"]
