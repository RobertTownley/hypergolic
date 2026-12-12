from unittest.mock import patch

from pydantic import BaseModel

from hypergolic.harness.app.core import App
from hypergolic.harness.catalog.builder import build_catalog
from hypergolic.harness.primitives.bundles import Role, Skill
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.watcher import PollResult, Watcher
from hypergolic.harness.project import Project


async def _run(inp, ctx):
    return None


def _by_key(blocks):
    return {(b.kind, b.id): b for b in blocks}


def test_relations_link_both_ways():
    tool = Tool(approval="ALLOW", id="deploy", name="Deploy", description="ship it", run=_run)
    child = Skill(id="child", name="Child", description="c", prompt="child body")
    parent = Skill(id="parent", name="Parent", description="p", prompt="body",
                   skills=[child], tools=[tool])
    app = App()
    app.register_role(Role(id="ops", name="Ops", prompt="you run ops", skills=[parent]))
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
    class Params(BaseModel):
        pr: int

    async def _poll(params, state, ctx):
        return PollResult.noop()

    app = App()
    app.use_defaults()
    app.append_system_prompt(prompt="be terse")
    proj = Project(id="p", name="P", description="d", git_root="/tmp/p")
    proj.register_watcher(Watcher(
        id="pr-feedback",
        name="PR Feedback",
        description="Watch PR reviews",
        params_schema=Params,
        delivery="wake",
        prompt="Address new comments.",
        poll=_poll,
    ))
    app.register_project(proj)
    blocks = _by_key(build_catalog(app))
    kinds = {b.kind for b in blocks.values()}
    assert kinds == {"prompt", "role", "skill", "tool", "watcher", "workflow", "project", "sandbox"}
    watcher_block = blocks[("watcher", "pr-feedback")]
    assert watcher_block.origin == "project:p"
    assert watcher_block.details["delivery"] == "wake"
    assert watcher_block.content == "Address new comments."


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


def test_extension_paths_map_to_app_and_layered_prompts_list_sources(tmp_path, monkeypatch):
    import hypergolic.config.settings as config
    from hypergolic.harness.app.state import app_context

    internals = tmp_path / "internals"
    monkeypatch.setattr(config, "INTERNALS_DIR", internals)
    ext_prompt = internals / "extensions" / "a1b2c3d4e5f6" / ("f" * 40) / ".agents" / "harness" / "PROMPT.md"
    ext_prompt.parent.mkdir(parents=True)
    ext_prompt.write_text("Team prompt.")

    user_prompt = tmp_path / "personal.md"
    user_prompt.write_text("Personal rules.")

    proj = Project(
        id="acme-store",
        name="Acme Store",
        description="d",
        git_root=str(tmp_path / "acme-store"),
        prompt_path=str(ext_prompt),
    )
    proj._extension_dir = ".agents/harness"
    proj._extension_sha = "f" * 40

    app = App()
    app.register_project(proj)

    with app_context(app):
        blocks = _by_key(build_catalog(app))
        assert blocks[("project", "acme-store")].path == "/app/.agents/harness/PROMPT.md"
        assert blocks[("project", "acme-store")].details["extension"] == ".agents/harness"

        proj.append_prompt(path=user_prompt)
        layered_blocks = _by_key(build_catalog(app))
        store_block = layered_blocks[("project", "acme-store")]
        assert store_block.content == "Team prompt.\n\nPersonal rules."
        assert not store_block.content_is_file
        assert "/app/.agents/harness/PROMPT.md" in store_block.path
