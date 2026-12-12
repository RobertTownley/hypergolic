from typing import Any
from unittest.mock import AsyncMock

from hypergolic.commands.registry import SHELL_COMMAND_ID
from hypergolic.harness.app.core import App
from hypergolic.harness.app.state import set_app
from hypergolic.harness.primitives.approval import ApprovalContext, always
from hypergolic.harness.primitives.bundles import Role
from hypergolic.harness.primitives.results import InputSchema, ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.harness.project import Project
from tests._factories import build_session, build_skill, commands_for
from tests.conftest import make_project, make_session


class Args(InputSchema):
    target: str


async def _tool_run(inp, _ctx):
    return ToolResult.text(f"ran {inp.target}")


def shorthand_tool(tool_id: str = "deploy", **overrides) -> Tool:
    fields: dict[str, Any] = dict(
        id=tool_id,
        name=tool_id.title(),
        description="Ship it.\nSecond paragraph of guidance.",
        input_schema=Args,
        run=_tool_run,
        approval="REQUIRE_APPROVAL",
    )
    fields.update(overrides)
    return Tool(**fields)


def _app_with(*, skills=(), tools=()) -> App:
    app = App()
    app.register_role(Role(id="generalist", name="G", prompt="t"))
    for skill in skills:
        app.register_skill(skill)
    if tools:
        app.register_tools(list(tools))
    app.register_project(Project(id="p-1", name="P", description="d", git_root="/tmp/p"))
    set_app(app)
    return app


def _session():
    make_project("p-1", "P", "/tmp/p")
    sid = make_session(project_id="p-1", sid="s1")
    return build_session(sid=sid, project_id="p-1", project_path="/tmp/p")


def test_a_tools_first_line_is_relevance_and_the_rest_is_guidance():
    command = shorthand_tool()
    assert command.description == "Ship it."
    assert command.guidance == "Second paragraph of guidance."


def test_a_string_approval_becomes_a_total_policy():
    decision = shorthand_tool().approval_policy(ApprovalContext(input=None, session=None))
    assert decision.decision == "REQUIRE_APPROVAL"


def test_the_registry_infers_the_argv_parser_a_declaration_left_out():
    _app_with(tools=[shorthand_tool()])
    command = commands_for(_session())["deploy"]
    assert command.usage.startswith("deploy")
    assert command.parse is not None
    assert command.parse(["prod"]) == Args(target="prod")


def test_a_declared_parser_and_usage_survive_the_registry():
    async def run(_inp, _ctx):
        return ToolResult.text("ok")

    declared = Tool(
        id="probe",
        name="Probe",
        description="Poke it.",
        usage="probe <thing>",
        approval=always("ALLOW"),
        run=run,
    )
    _app_with(skills=[build_skill("probing", prompt="p", tools=[declared])])
    resolved = commands_for(_session())["probe"]
    assert resolved.usage == "probe <thing>"
    assert resolved.origin == "skill:probing"
    assert resolved.run is declared.run


def test_skill_tools_are_reachable_without_activation():
    _app_with(skills=[build_skill("deployment", prompt="how to ship", tools=[shorthand_tool()])])
    commands = commands_for(_session())
    assert "deploy" in commands
    assert commands["deploy"].origin == "skill:deployment"


def test_a_prompt_only_skill_becomes_documentation_with_nothing_to_invoke():
    _app_with(skills=[build_skill("acme-database", prompt="guidance body")])
    commands = commands_for(_session())
    assert not commands["acme-database"].invocable
    assert "guidance body" in commands["acme-database"].guidance


def test_a_skill_with_tools_still_publishes_its_guidance():
    _app_with(skills=[build_skill("deployment", prompt="how to ship", tools=[shorthand_tool()])])
    commands = commands_for(_session())
    assert "how to ship" in commands["deployment"].guidance
    assert not commands["deployment"].invocable


def test_guidance_rides_the_tool_a_skill_names_after_itself():
    tool = shorthand_tool().model_copy(update={"id": "design", "guidance": ""})
    _app_with(skills=[build_skill("design", prompt="read the design first", tools=[tool])])
    command = commands_for(_session())["design"]
    assert command.invocable
    assert "read the design first" in command.guidance


def test_a_skill_annotates_a_co_named_command_it_does_not_own():
    tool = shorthand_tool().model_copy(update={"id": "git", "guidance": "one subcommand per call"})
    _app_with(
        tools=[tool],
        skills=[build_skill("git", prompt="commit as you go", tools=[shorthand_tool("merge")])],
    )
    commands = commands_for(_session())
    assert commands["git"].invocable
    assert "one subcommand per call" in commands["git"].guidance
    assert "commit as you go" in commands["git"].guidance
    assert "merge" in commands


def test_a_co_named_tools_own_guidance_survives_the_skill_prompt():
    tool = shorthand_tool().model_copy(update={"id": "git", "guidance": "one subcommand per call"})
    _app_with(skills=[build_skill("git", prompt="commit as you go", tools=[tool])])
    guidance = commands_for(_session())["git"].guidance
    assert "one subcommand per call" in guidance
    assert "commit as you go" in guidance


def test_the_shell_is_the_wire_tool_and_never_a_command():
    _app_with()
    assert SHELL_COMMAND_ID not in commands_for(_session())


def test_only_a_dispatched_child_can_conclude_and_with_its_roles_schema():
    from hypergolic.contrib.roles.review import REVIEW_CONCLUSION, Review

    app = _app_with()
    app.register_role(Role(id="reviewer", name="R", prompt="r", conclusion_schema=REVIEW_CONCLUSION))
    top = _session()
    assert "conclude" not in commands_for(top)
    conducted = top.model_copy(update={"parent_id": "p", "conducted_by": "p"})
    assert "conclude" not in commands_for(conducted)

    child = top.model_copy(update={"parent_id": "p", "role": "reviewer"})
    conclude = commands_for(child)["conclude"]
    assert conclude.input_schema is REVIEW_CONCLUSION
    assert "`verdict`" in conclude.guidance
    assert conclude.parse is not None
    parsed = conclude.parse(['{"status": "success", "verdict": "approve"}'])
    assert isinstance(parsed.root, Review)


async def test_conclude_records_the_validated_input_for_the_end_of_turn():
    from hypergolic.dispatch.state import _conclusions, pop_conclusion

    _app_with()
    child = _session().model_copy(update={"parent_id": "p"})
    conclude = commands_for(child)["conclude"]
    inp = conclude.parse(['{"status": "failure", "message": "no key"}'])
    try:
        result = await conclude.run(inp, ToolContext(session=child, broadcast=AsyncMock(), tool_id="conclude"))
        assert not result.is_error
        recorded = pop_conclusion(child.id)
        assert recorded is not None and recorded.data == {"status": "failure", "message": "no key"}
    finally:
        _conclusions.clear()


def _dispatching_app(**limits) -> App:
    app = App(**limits)
    app.register_role(Role(
        id="generalist", name="G", prompt="t", dispatch_targets=["generalist"],
    ))
    return app


def test_a_conducted_session_restarts_the_dispatch_depth(monkeypatch):
    from hypergolic.commands.registry import can_dispatch

    app = _dispatching_app(max_dispatch_depth=2)
    conductor = build_session("cond", role="generalist")
    replay = build_session("replay", role="generalist", parent_id="cond", conducted_by="cond")
    child = build_session("child", role="generalist", parent_id="replay")
    rows = {s.id: s for s in (conductor, replay, child)}
    monkeypatch.setattr("hypergolic.sessions.operations.load_session", rows.__getitem__)

    assert [can_dispatch(app, s) for s in (conductor, replay, child)] == [True, True, False]


def test_nested_conducting_stops_at_the_chain_depth_cap(monkeypatch):
    from hypergolic.commands.registry import can_dispatch

    app = _dispatching_app(max_dispatch_depth=3, max_chain_depth=4)
    sessions = [build_session("s0", role="generalist")]
    for i in range(1, 5):
        sessions.append(build_session(f"s{i}", role="generalist", parent_id=f"s{i-1}", conducted_by=f"s{i-1}"))
    rows = {s.id: s for s in sessions}
    monkeypatch.setattr("hypergolic.sessions.operations.load_session", rows.__getitem__)

    assert [can_dispatch(app, s) for s in sessions] == [True, True, True, False, False]


def test_a_parent_that_fails_to_load_still_counts(monkeypatch):
    from hypergolic.commands.registry import can_dispatch

    app = _dispatching_app(max_dispatch_depth=2)
    child = build_session("child", role="generalist", parent_id="gone")

    def missing(_sid):
        raise LookupError

    monkeypatch.setattr("hypergolic.sessions.operations.load_session", missing)

    assert not can_dispatch(app, child)


def test_session_commands_queries_workflow_and_parent_chain_once(monkeypatch):
    from hypergolic.commands.registry import session_commands

    set_app(_dispatching_app(max_dispatch_depth=3))
    parent = build_session("parent", role="generalist")
    child = build_session("child", role="generalist", parent_id="parent")
    wf_calls = 0
    load_calls = 0

    def fake_wf(_sid):
        nonlocal wf_calls
        wf_calls += 1

    def fake_load(sid):
        nonlocal load_calls
        load_calls += 1
        assert sid == "parent"
        return parent

    monkeypatch.setattr("hypergolic.commands.registry.get_session_workflow", fake_wf)
    monkeypatch.setattr("hypergolic.sessions.operations.load_session", fake_load)

    commands = session_commands(child)
    assert "dispatch" in commands and "evaluate" in commands
    assert wf_calls == 1
    assert load_calls == 1


def test_resolve_prompt_caches_file_reads_until_modified(tmp_path):
    import os

    from hypergolic.harness.primitives.bundles import Skill, resolve_prompt

    prompt_file = tmp_path / "SKILL.md"
    prompt_file.write_text("v1")
    skill = Skill(id="s", name="S", description="d", prompt_path=str(prompt_file))
    app = _app_with()

    assert resolve_prompt(skill, app) == "v1"
    prompt_file.write_text("v2-updated")
    st = prompt_file.stat()
    os.utime(prompt_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    assert resolve_prompt(skill, app) == "v2-updated"
