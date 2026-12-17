"""Tests for hypergolic.harness.app.validation."""


import pytest

from hypergolic.config.models import Model, Pricing
from hypergolic.gates.model import AgenticReview, Parallel
from hypergolic.harness.app.core import App
from hypergolic.harness.app.validation import (
    _collect_all_skills,
    _detect_skill_cycles,
    validate_app,
)
from hypergolic.harness.primitives.bundles import (
    OutputSchema,
    Role,
    Workflow,
    WorkflowState,
)
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.project import Project
from tests._factories import build_skill as _skill


async def _noop(inp, ctx):
    return "ok"


def _tool(tid: str) -> Tool:
    return Tool(approval="ALLOW", id=tid, name=tid, description="d", run=_noop)


def _app(*roles: Role) -> App:
    """App with a generalist role (validation's baseline requirement)."""
    app = App()
    app.register_role(Role(id="generalist", name="Generalist", prompt="test"))
    for role in roles:
        app.register_role(role)
    return app


def _project(git_root: str, pid: str = "p1", **kwargs) -> Project:
    return Project(id=pid, name=pid.upper(), description="d", git_root=git_root, **kwargs)


def _workflow(states: list[WorkflowState] | None = None, **kwargs) -> Workflow:
    return Workflow(
        id="wf1",
        name="WF",
        description="d",
        initial_state=kwargs.pop("initial_state", "s1"),
        states=states or [WorkflowState(id="s1", name="S1", prompt="t")],
        **kwargs,
    )


def test_collect_all_skills_flat():
    a, b = _skill("a"), _skill("b")
    assert [s.id for s in _collect_all_skills([a, b])] == ["a", "b"]


def test_collect_all_skills_nested():
    a = _skill("a", children=[_skill("b", children=[_skill("c")])])
    assert [s.id for s in _collect_all_skills([a])] == ["a", "b", "c"]


def test_collect_all_skills_empty():
    assert _collect_all_skills([]) == []


def test_detect_no_cycles_linear():
    a = _skill("a", children=[_skill("b")])
    b = _skill("b")
    assert _detect_skill_cycles([a, a.skills[0], b]) == []


def test_detect_direct_cycle():
    a = _skill("a", children=[_skill("b")])
    b = _skill("b", children=[_skill("a")])
    errors = _detect_skill_cycles([a, a.skills[0], b, b.skills[0]])
    assert any("Circular skill dependency" in e for e in errors)


def test_detect_indirect_cycle():
    a = _skill("a", children=[_skill("b")])
    b = _skill("b", children=[_skill("c")])
    c = _skill("c", children=[_skill("a")])
    errors = _detect_skill_cycles([a, a.skills[0], b, b.skills[0], c, c.skills[0]])
    assert any("Circular skill dependency" in e for e in errors)


def test_detect_cycles_empty():
    assert _detect_skill_cycles([]) == []


def test_detect_no_cycle_diamond():
    a = _skill("a", children=[_skill("b"), _skill("c")])
    b = _skill("b", children=[_skill("d")])
    c = _skill("c", children=[_skill("d")])
    all_skills = [a, a.skills[0], a.skills[1], b, b.skills[0], c, c.skills[0], _skill("d")]
    assert _detect_skill_cycles(all_skills) == []


def test_validate_no_roles_error():
    errors = validate_app(App())
    assert any("No roles registered" in e for e in errors)


def test_validate_missing_generalist_role():
    app = App()
    app.register_role(Role(id="other", name="Other", prompt="test"))
    errors = validate_app(app)
    assert any("generalist" in e for e in errors)


def test_validate_roles_ok():
    errors = validate_app(_app())
    assert not any("role" in e.lower() for e in errors)


def test_validate_duplicate_tool_ids_app_level():
    app = _app()
    app.register_tool(_tool("dup"))
    app.register_tool(_tool("dup"))
    errors = validate_app(app)
    assert any("Duplicate tool ID" in e and "dup" in e for e in errors)


def test_validate_tool_ids_in_workflow():
    app = _app()
    app.register_workflow(_workflow(tools=[_tool("wf-tool"), _tool("wf-tool")]))
    errors = validate_app(app)
    assert any("Duplicate tool ID" in e and "wf-tool" in e for e in errors)


def test_validate_project_git_root_not_exist():
    app = _app()
    app.register_project(_project("/nonexistent/path/that/does/not/exist"))
    errors = validate_app(app)
    assert any("git_root does not exist" in e for e in errors)


def test_validate_workflow_initial_state_missing():
    app = _app()
    app.register_workflow(_workflow(initial_state="nonexistent"))
    errors = validate_app(app)
    assert any("initial_state" in e and "nonexistent" in e for e in errors)


@pytest.mark.parametrize("next_state,expect_error", [("ghost-state", True), (None, False)])
def test_validate_workflow_output_next_state(next_state, expect_error):
    app = _app()
    output = OutputSchema(
        outcome="done",
        schema={"type": "object", "properties": {}},
        next_state=next_state,
    )
    state = WorkflowState(id="s1", name="S1", prompt="t", output_schemas=[output])
    app.register_workflow(_workflow(states=[state]))
    errors = validate_app(app)
    assert any("ghost-state" in e for e in errors) == expect_error


def test_validate_duplicate_skill_ids_top_level():
    app = _app()
    app.register_skill(_skill("dup"))
    app.register_skill(_skill("dup"))
    errors = validate_app(app)
    assert any("Duplicate skill ID" in e and "dup" in e for e in errors)


def test_validate_duplicate_nested_skill_id_conflicts_with_top_level():
    app = _app()
    app.register_skill(_skill("parent", children=[_skill("same-id")]))
    app.register_skill(_skill("same-id"))
    errors = validate_app(app)
    assert any("Duplicate skill ID" in e and "same-id" in e for e in errors)


def test_validate_skill_on_app_and_role_is_not_duplicate():
    # Same skill ID across different registration sources is intentional.
    shared = _skill("shared")
    app = _app()
    role = app.get_role("generalist")
    assert role is not None
    role.skills.append(shared)
    app.register_skill(shared)
    errors = validate_app(app)
    assert not any("Duplicate skill ID" in e for e in errors)


def test_validate_skill_on_multiple_roles_is_not_duplicate():
    shared = _skill("shared")
    app = _app(Role(id="other", name="Other", prompt="p", skills=[shared]))
    role = app.get_role("generalist")
    assert role is not None
    role.skills.append(shared)
    errors = validate_app(app)
    assert not any("Duplicate skill ID" in e for e in errors)


def test_validate_different_instances_same_id_on_app_and_role_is_not_duplicate():
    # Distinct skill instances that share an ID (e.g. a user re-declaring a
    # built-in skill) represent the same skill and should not be flagged.
    app = _app()
    role = app.get_role("generalist")
    assert role is not None
    role.skills.append(_skill("shared"))
    app.register_skill(_skill("shared"))
    errors = validate_app(app)
    assert not any("Duplicate skill ID" in e for e in errors)


def test_validate_reports_missing_model_prompt_path(tmp_path):
    missing = tmp_path / "nope.md"
    model = Model(
        key="m", label="M", id="m-1", prompt_path=str(missing),
        pricing=Pricing(input=1.0, output=1.0, cache_write=1.0, cache_read=1.0),
    )
    app = App(models=[model], default_model="m", utility_model="m")
    app.register_role(Role(id="generalist", name="Generalist", prompt="test"))
    assert f"Model 'm' prompt_path not found: {missing}" in validate_app(app)


def test_validate_reports_unknown_agentic_review_model(tmp_path):
    app = _app()
    app.harness_merge_gates = [AgenticReview(model="ultra")]
    app.register_project(_project(str(tmp_path), merge_gates=[
        Parallel(AgenticReview(model="opus"), AgenticReview(model="mega")),
    ]))
    errors = validate_app(app)
    assert "AgenticReview model 'ultra' is not a configured model" in errors
    assert "AgenticReview model 'mega' is not a configured model" in errors
    assert not any("'opus'" in e for e in errors)


def test_validate_custom_default_role_ok():
    app = App(default_role="reviewer")
    app.register_role(Role(id="reviewer", name="Reviewer", prompt="test"))
    errors = validate_app(app)
    assert not any("default_role" in e for e in errors)


def test_validate_unregistered_default_role_error():
    app = App(default_role="missing-role")
    app.register_role(Role(id="generalist", name="Generalist", prompt="test"))
    errors = validate_app(app)
    assert any("default_role 'missing-role' is not a registered role" in e for e in errors)


def test_validate_default_project_ok(tmp_path):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    app = App(default_project="p1")
    app.register_role(Role(id="generalist", name="Generalist", prompt="test"))
    app.register_project(_project(str(repo), pid="p1"))
    assert validate_app(app) == []


def test_validate_unregistered_default_project_error():
    app = App(default_project="missing-proj")
    app.register_role(Role(id="generalist", name="Generalist", prompt="test"))
    errors = validate_app(app)
    assert any("default_project 'missing-proj' is not a registered project" in e for e in errors)


def test_validate_unconfigured_default_and_utility_models():
    app = App()
    app.register_role(Role(id="generalist", name="Generalist", prompt="test"))
    app.default_model = "nonexistent-default"
    app.utility_model = "nonexistent-utility"
    errors = validate_app(app)
    assert any("default_model 'nonexistent-default'" in e for e in errors)
    assert any("utility_model 'nonexistent-utility'" in e for e in errors)
