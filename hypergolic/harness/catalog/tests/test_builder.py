from unittest.mock import patch

from hypergolic.harness.app.core import App
from hypergolic.harness.catalog.builder import build_catalog
from hypergolic.harness.primitives.bundles import Role, Skill
from hypergolic.output import CHAT_OUTPUT
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.project import Project


async def _run(inp, ctx):
    return None


def _by_key(blocks):
    return {(b.kind, b.id): b for b in blocks}


def test_relations_link_both_ways():
    tool = Tool(id="deploy", name="Deploy", description="ship it", run=_run)
    child = Skill(id="child", name="Child", description="c", prompt="child body")
    parent = Skill(id="parent", name="Parent", description="p", prompt="body",
                   skills=[child], tools=[tool])
    app = App()
    app.register_role(Role(id="ops", name="Ops", prompt="you run ops", skills=[parent], output_format=CHAT_OUTPUT))
    blocks = _by_key(build_catalog(app))

    parent_rels = {(r.label, r.ref.kind, r.ref.id) for r in blocks[("skill", "parent")].relations}
    assert ("subskill", "skill", "child") in parent_rels
    assert ("tool", "tool", "deploy") in parent_rels
    assert ("used by", "role", "ops") in parent_rels
    tool_rels = {(r.label, r.ref.id) for r in blocks[("tool", "deploy")].relations}
    assert ("used by", "parent") in tool_rels
    assert blocks[("tool", "deploy")].origin == "skill:parent"
    assert blocks[("skill", "child")].origin == "skill:parent"
    assert blocks[("role", "ops")].content == "you run ops"
    assert not blocks[("role", "ops")].content_is_file


def test_defaults_catalog_covers_every_kind():
    app = App()
    app.use_defaults()
    app.append_system_prompt(prompt="be terse")
    app.register_project(Project(id="p", name="P", description="d", git_root="/tmp/p"))
    kinds = {b.kind for b in build_catalog(app)}
    assert kinds == {"prompt", "role", "skill", "tool", "workflow", "project", "sandbox"}


def test_builtin_prompts_map_to_package_mount():
    app = App()
    app.use_defaults()
    base = _by_key(build_catalog(app))[("prompt", "base")]
    assert base.builtin
    assert base.path.startswith("/hypergolic/")
    assert base.content.strip()


def test_sandbox_block_renders_spec_and_links_project():
    app = App()
    app.register_project(Project(id="p", name="P", description="d", git_root="/tmp/p"))
    blocks = _by_key(build_catalog(app))
    sandboxes = [b for b in blocks.values() if b.kind == "sandbox"]
    assert len(sandboxes) == 1
    assert sandboxes[0].language == "yaml"
    assert "containers" in sandboxes[0].content
    project_rels = {(r.label, r.ref.kind) for r in blocks[("project", "p")].relations}
    assert ("sandbox", "sandbox") in project_rels


def test_broken_prompt_fn_does_not_drop_catalog():
    def boom(app):
        raise RuntimeError("nope")

    app = App()
    app.register_skill(Skill(id="bad", name="Bad", description="b", prompt_fn=boom))
    app.register_skill(Skill(id="good", name="Good", description="g", prompt="ok"))
    blocks = _by_key(build_catalog(app))
    assert "could not be resolved" in blocks[("skill", "bad")].content
    assert blocks[("skill", "good")].content == "ok"


def test_catalog_endpoint(api_client):
    app = App()
    app.register_skill(Skill(id="s", name="S", description="d", prompt="hello"))
    with patch("hypergolic.harness.catalog.router.get_app", return_value=app):
        resp = api_client.get("/api/harness/catalog")
    assert resp.status_code == 200
    assert any(b["kind"] == "skill" and b["id"] == "s" for b in resp.json())
