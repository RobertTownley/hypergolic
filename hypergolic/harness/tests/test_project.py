"""Tests for hypergolic.harness.project."""

import pytest
from pydantic import ValidationError

from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.project import Project
from hypergolic.sandbox.model.containers import Container
from hypergolic.sandbox.model.sandbox import DEFAULT_SANDBOX_ID, ProjectSandbox
from tests._factories import build_skill as _skill
from tests._factories import build_workflow as _workflow


async def _noop(inp, ctx):
    return "ok"


def _tool(tid: str = "t1") -> Tool:
    return Tool(approval="ALLOW", id=tid, name=tid, description="d", run=_noop)


def test_project_minimal_construction():
    p = Project(id="p1", name="P1", description="desc", git_root="/tmp")
    assert p.id == "p1"
    assert p.name == "P1"
    assert p.description == "desc"
    assert p.git_root == "/tmp"
    assert p.prompt_path is None
    assert p.prompt is None
    assert p.prompt_fn is None
    assert p.tools == []
    assert p.skills == []
    assert p.workflows == []


def test_project_with_prompt():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", prompt="Hello")
    assert p.prompt == "Hello"


def test_project_with_prompt_path():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", prompt_path="/some/path.md")
    assert p.prompt_path == "/some/path.md"


def test_project_with_prompt_fn():
    def fn(app): return "dynamic"
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", prompt_fn=fn)
    assert p.prompt_fn is fn


def test_project_prompt_exclusivity_raises():
    with pytest.raises(ValidationError):
        Project(id="p1", name="P1", description="d", git_root="/tmp", prompt="inline", prompt_path="/some/path.md")


def test_project_prompt_fn_and_prompt_raises():
    with pytest.raises(ValidationError):
        Project(id="p1", name="P1", description="d", git_root="/tmp", prompt="inline", prompt_fn=lambda app: "fn")


def test_register_tool():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_tool(_tool("t1"))
    assert len(p.tools) == 1
    assert p.tools[0].id == "t1"


def test_register_tools():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_tools([_tool("t1"), _tool("t2")])
    assert len(p.tools) == 2


def test_register_skill():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_skill(_skill("s1"))
    assert len(p.skills) == 1
    assert p.skills[0].id == "s1"


def test_register_skills():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_skills([_skill("s1"), _skill("s2")])
    assert len(p.skills) == 2


def test_register_workflow():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_workflow(_workflow("wf1"))
    assert len(p.workflows) == 1
    assert p.workflows[0].id == "wf1"


def test_register_workflows():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_workflows([_workflow("wf1"), _workflow("wf2")])
    assert len(p.workflows) == 2


def test_project_with_initial_tools():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", tools=[_tool("t1")])
    assert len(p.tools) == 1


def test_project_with_initial_skills():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", skills=[_skill("s1")])
    assert len(p.skills) == 1


def test_project_with_initial_workflows():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", workflows=[_workflow("wf1")])
    assert len(p.workflows) == 1


def test_configure_sandbox_rejects_reserved_default_id():
    sandbox = ProjectSandbox(
        id=DEFAULT_SANDBOX_ID, containers=[Container(id="only", image="alpine")]
    )
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    with pytest.raises(ValueError, match="reserved"):
        p.configure_sandbox(sandbox)


def test_unconfigured_project_resolves_to_default_sandbox():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    resolved = p.resolved_sandbox
    assert resolved is not None
    assert resolved.id == DEFAULT_SANDBOX_ID
    # Memoized: same instance on repeat access (no per-turn re-allocation).
    assert p.resolved_sandbox is resolved


def test_opted_out_project_has_no_sandbox():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.configure_sandbox(None)
    assert p.resolved_sandbox is None


def test_default_cmd_tool_memoized():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    first = p.default_cmd_tool()
    assert first is not None
    assert first.id == "cmd"
    # Same instance on repeat access — the per-turn build path does no work
    # after the first call.
    assert p.default_cmd_tool() is first


def test_default_cmd_tool_none_when_opted_out():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.configure_sandbox(None)
    assert p.default_cmd_tool() is None


def test_project_prompt_layering_and_set_prompt(tmp_path):
    from hypergolic import App
    from hypergolic.harness.primitives.bundles import resolve_prompt

    extra_file = tmp_path / "personal.md"
    extra_file.write_text("Personal rules.")
    p = Project(id="p1", name="P1", description="d", git_root="/tmp", prompt="Team base.")
    p.prepend_prompt(prompt="Org header.")
    p.append_prompt(path=extra_file)
    assert resolve_prompt(p, App()) == "Org header.\n\nTeam base.\n\nPersonal rules."

    p.set_prompt(prompt="Updated base.")
    assert resolve_prompt(p, App()) == "Org header.\n\nUpdated base.\n\nPersonal rules."

    p.set_prompt(prompt="Clean base.", clear_layers=True)
    assert resolve_prompt(p, App()) == "Clean base."


def test_project_scoped_skill_overrides_isolate_shared_skills():
    from hypergolic import App
    from hypergolic.harness.primitives.bundles import Skill, resolve_prompt

    shared_sub = Skill(id="sub", name="Sub", description="d", prompt="Team sub.")
    shared_parent = Skill(id="parent", name="Parent", description="d", prompt="Team parent.", skills=[shared_sub])

    p1 = Project(id="p1", name="P1", description="d", git_root="/tmp", skills=[shared_parent])
    p2 = Project(id="p2", name="P2", description="d", git_root="/tmp", skills=[shared_parent])

    p1.append_skill_prompt("sub", prompt="P1 personal.")
    p1.modify_skill("sub", add_tools=[_tool("personal_tool")])
    p1.override_skill("parent", description="Customized parent")

    app = App()
    p1_sub = p1.get_skill("sub")
    p2_sub = p2.get_skill("sub")
    assert p1_sub is not None and p2_sub is not None
    assert resolve_prompt(p1_sub, app) == "Team sub.\n\nP1 personal."
    assert resolve_prompt(p2_sub, app) == "Team sub."
    assert [t.id for t in p1_sub.tools] == ["personal_tool"]
    assert p2_sub.tools == []
    assert p1.skills[0].description == "Customized parent"
    assert p2.skills[0].description == "d"


def test_project_replace_and_modify_sandbox():
    sb = ProjectSandbox(id="team-sb", containers=[Container(id="dev", image="alpine")])
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.configure_sandbox(sb)
    assert [t.id for t in p.tools] == ["cmd"]

    updated = p.modify_sandbox(
        lambda s: s.allow_egress("api.example.com")
    )
    assert updated is not None
    assert updated.egress.hosts == ["api.example.com"]
    assert [t.id for t in p.tools] == ["cmd"]
    assert sb.egress.hosts == []

    p.replace_sandbox(None)
    assert p.resolved_sandbox is None
    assert [t.id for t in p.tools] == []


def test_project_mcp_server_registration():
    p = Project(id="p1", name="P1", description="d", git_root="/tmp")
    p.register_mcp_server("pganalyze", url="https://pganalyze.example.com/mcp")
    assert "pganalyze" in p._mcp_servers
    p.remove_mcp_server("pganalyze")
    assert "pganalyze" not in p._mcp_servers
    with pytest.raises(KeyError):
        p.remove_mcp_server("pganalyze")
