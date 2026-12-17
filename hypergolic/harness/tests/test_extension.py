from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import hypergolic.config.settings as config
import hypergolic.harness.extension as extension
from hypergolic.harness.extension import (
    ExtensionError,
    load_extension,
    use_session_workspace,
)

_EXTENSION = '''
from hypergolic import Extension, Project

from .naming import NAME


def build(ctx):
    return Project(id="storefront", name=NAME, description="d", git_root=str(ctx.repo))


extension = Extension(project=build)
'''


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _write(repo: Path, name: str, dependencies: tuple[str, ...] = ("hypergolic>=0",)) -> None:
    ext = repo / "harness"
    ext.mkdir(exist_ok=True)
    (ext / "extension.py").write_text(_EXTENSION)
    listed = ", ".join(f'"{d}"' for d in dependencies)
    (ext / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "0"\ndependencies = [{listed}]\n')
    (ext / "naming.py").write_text(f"NAME = {name!r}\n")


def _commit(repo: Path) -> None:
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INTERNALS_DIR", tmp_path / "internals")
    root = tmp_path / "storefront"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _write(root, "Main")
    _commit(root)
    return root


def test_default_ref_loads_main_not_the_checked_out_branch(repo):
    _git(repo, "checkout", "-q", "-b", "feature")
    _write(repo, "Feature")
    _commit(repo)
    project = load_extension(repo / "harness")
    assert project.name == "Main"
    assert project.git_root == str(repo.resolve())
    assert project._extension_dir == "harness"


def test_ref_none_loads_the_working_tree(repo):
    _write(repo, "Uncommitted")
    assert load_extension(repo / "harness", ref=None).name == "Uncommitted"


def test_reload_picks_up_new_commits_on_main(repo):
    assert load_extension(repo / "harness").name == "Main"
    _write(repo, "Updated")
    _commit(repo)
    assert load_extension(repo / "harness").name == "Updated"


def test_working_tree_reload_re_imports_submodules(repo):
    assert load_extension(repo / "harness", ref=None).name == "Main"
    _write(repo, "Edited")
    assert load_extension(repo / "harness", ref=None).name == "Edited"


_OPTIONS_EXTENSION = '''
from typing import Literal

from pydantic import BaseModel

from hypergolic import Extension, Project


class Options(BaseModel):
    role: Literal["dev", "nondev"] = "dev"
    access: list[str] = []


def build(ctx):
    name = f"{ctx.options.role}:{','.join(ctx.options.access)}"
    return Project(id="storefront", name=name, description="d", git_root=str(ctx.repo))


extension = Extension(project=build, options=Options)
'''


def test_options_reach_the_extension(repo):
    (repo / "harness" / "extension.py").write_text(_OPTIONS_EXTENSION)
    project = load_extension(repo / "harness", ref=None, options={"role": "nondev", "access": ["figma"]})
    assert project.name == "nondev:figma"


def test_option_defaults_apply_when_omitted(repo):
    (repo / "harness" / "extension.py").write_text(_OPTIONS_EXTENSION)
    assert load_extension(repo / "harness", ref=None).name == "dev:"


def test_unknown_option_is_rejected(repo):
    (repo / "harness" / "extension.py").write_text(_OPTIONS_EXTENSION)
    with pytest.raises(ExtensionError, match=r"Unknown app\.extend options .*: acess; expected access, role"):
        load_extension(repo / "harness", ref=None, options={"acess": ["figma"]})


def test_invalid_option_value_is_rejected(repo):
    (repo / "harness" / "extension.py").write_text(_OPTIONS_EXTENSION)
    with pytest.raises(ExtensionError, match=r"Invalid app\.extend options"):
        load_extension(repo / "harness", ref=None, options={"role": "admin"})


def test_options_without_an_options_model_are_rejected(repo):
    with pytest.raises(ExtensionError, match=r"takes no options; got role"):
        load_extension(repo / "harness", ref=None, options={"role": "dev"})


def test_reserved_option_names_are_rejected(repo):
    reserved = _OPTIONS_EXTENSION.replace('access: list[str] = []', 'ref: str = ""')
    (repo / "harness" / "extension.py").write_text(reserved)
    with pytest.raises(ExtensionError, match=r"options can't be named ref"):
        load_extension(repo / "harness", ref=None)


def test_incompatible_hypergolic_version_is_rejected(repo):
    _write(repo, "Main", dependencies=("hypergolic<0.0.1",))
    with pytest.raises(ExtensionError, match=r"hypergolic<0\.0\.1 \(installed "):
        load_extension(repo / "harness", ref=None)


def test_missing_dependency_is_reported_before_import(repo):
    _write(repo, "Main", dependencies=("not-a-real-package-xyz>=1",))
    (repo / "harness" / "naming.py").write_text("import not_a_real_package_xyz\nNAME = 'x'\n")
    with pytest.raises(ExtensionError, match=r"not installed\)\. Run `uv add 'not-a-real-package-xyz>=1'`"):
        load_extension(repo / "harness", ref=None)


def test_extension_without_pyproject_loads(repo):
    (repo / "harness" / "pyproject.toml").unlink()
    assert load_extension(repo / "harness", ref=None).name == "Main"


def test_malformed_dependencies_name_the_pyproject(repo):
    (repo / "harness" / "pyproject.toml").write_text("[project]\ndependencies = 'httpx'\n")
    with pytest.raises(ExtensionError, match=r"dependencies must be a list of strings"):
        load_extension(repo / "harness", ref=None)


def test_dependency_excluded_by_marker_is_skipped(repo):
    _write(repo, "Main", dependencies=("not-a-real-package-xyz; python_version < '3'",))
    assert load_extension(repo / "harness", ref=None).name == "Main"


def test_missing_ref_names_the_ref_option(repo):
    with pytest.raises(ExtensionError, match=r"pass app\.extend\(\.\.\., ref=\.\.\.\)"):
        load_extension(repo / "harness", ref="trunk")


def test_git_root_must_be_the_host_checkout(repo):
    (repo / "harness" / "extension.py").write_text(
        _EXTENSION.format(spec=">=0").replace("str(ctx.repo)", '"/elsewhere"')
    )
    with pytest.raises(ExtensionError, match=r"git_root must be ctx\.repo"):
        load_extension(repo / "harness", ref=None)


def test_missing_extension_file_is_rejected(tmp_path):
    with pytest.raises(ExtensionError, match=r"No extension\.py"):
        load_extension(tmp_path)


def test_session_workspace_override_loads_unlanded_edits(repo, tmp_path, monkeypatch):
    workspace = tmp_path / "session"
    _git(repo, "worktree", "add", "-q", "-b", "session", str(workspace))
    _write(workspace, "Session")
    monkeypatch.setattr(extension, "_session_workspace", None)
    use_session_workspace(str(repo), str(workspace))
    project = load_extension(repo / "harness")
    assert project.name == "Session"
    assert project.git_root == str(repo.resolve())


def test_workspace_override_for_another_repo_is_ignored(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(extension, "_session_workspace", None)
    use_session_workspace(str(tmp_path / "other"), str(tmp_path / "wt"))
    assert load_extension(repo / "harness").name == "Main"


def test_workspace_without_extension_is_rejected(repo, tmp_path, monkeypatch):
    workspace = tmp_path / "session"
    _git(repo, "worktree", "add", "-q", "-b", "session", str(workspace))
    _git(workspace, "rm", "-rq", "harness")
    monkeypatch.setattr(extension, "_session_workspace", None)
    use_session_workspace(str(repo), str(workspace))
    with pytest.raises(ExtensionError, match="session workspace"):
        load_extension(repo / "harness")


def test_loads_from_main_even_when_subdir_missing_on_checked_out_branch(repo):
    _git(repo, "checkout", "-q", "-b", "older-branch")
    _git(repo, "rm", "-rq", "harness")
    _commit(repo)
    assert not (repo / "harness").exists()
    project = load_extension(repo / "harness", ref="main")
    assert project.name == "Main"
    assert project.extension_dir == "harness"
    assert project.extension_sha is not None and len(project.extension_sha) == 40


def test_default_ref_falls_back_to_origin_main(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INTERNALS_DIR", tmp_path / "internals")
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    _git(upstream, "init", "-q", "-b", "main")
    _write(upstream, "OriginMain")
    _commit(upstream)

    local = tmp_path / "local"
    _git(tmp_path, "clone", "-q", str(upstream), str(local))
    _git(local, "checkout", "-q", "-b", "topic")
    _git(local, "branch", "-D", "main")

    project = load_extension(local / "harness")
    assert project.name == "OriginMain"


def test_ref_sequence_uses_first_existing_ref(repo):
    project = load_extension(repo / "harness", ref=("trunk", "main"))
    assert project.name == "Main"


def test_dependency_groups_dev_and_include_group_are_checked(repo):
    (repo / "harness" / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0"\ndependencies = []\n\n'
        '[dependency-groups]\nbase = ["not-installed-pkg-abc>=1"]\n'
        'dev = [{include-group = "base"}]\n'
    )
    with pytest.raises(ExtensionError, match=r"not-installed-pkg-abc>=1 \(not installed\)"):
        load_extension(repo / "harness", ref=None)


def test_tool_hypergolic_dependencies_are_checked(repo):
    (repo / "harness" / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "0"\ndependencies = []\n\n'
        '[tool.hypergolic]\ndependencies = ["not-installed-pkg-def>=2"]\n'
    )
    with pytest.raises(ExtensionError, match=r"not-installed-pkg-def>=2 \(not installed\)"):
        load_extension(repo / "harness", ref=None)


def test_extension_context_queries_app_capabilities(repo):
    from hypergolic import App, Skill, Tool

    async def _noop(inp, ctx):
        return "ok"

    (repo / "harness" / "extension.py").write_text(
        "from hypergolic import Extension, Project\n"
        "def build(ctx):\n"
        "    flags = f\"{ctx.has_tool('t1')},{ctx.has_skill('s1')},{ctx.has_mcp_server('m1')}\"\n"
        "    return Project(id='storefront', name=flags, description='d', git_root=str(ctx.repo))\n"
        "extension = Extension(project=build)\n"
    )
    app = App()
    app.register_tool(Tool(approval="ALLOW", id="t1", name="t1", description="d", run=_noop))
    app.register_skill(Skill(id="s1", name="s1", description="d", prompt="p"))
    app.register_mcp_server("m1", url="https://example.com/mcp")
    project = app.extend(repo / "harness", ref=None)
    assert project.name == "True,True,True"


def test_extend_on_error_warn_creates_degraded_project_and_surfaces_in_validation(repo):
    from hypergolic import App, Role
    from hypergolic.harness.app.validation import validate_app

    _write(repo, "Main", dependencies=("missing-pkg-for-warn>=1",))
    app = App()
    app.register_role(Role(id="generalist", name="Generalist", prompt="p"))
    project = app.extend(repo / "harness", ref=None, on_error="warn", project_id="storefront")
    assert project.load_error is not None
    project.append_prompt(prompt="personal layer")
    project.override_tool("nonexistent", timeout=10)
    project.modify_skill("nonexistent", remove_tools=["x"])
    errors = validate_app(app)
    assert any("Project 'storefront' extension failed to load" in e for e in errors)


def test_plugin_object_and_git_plugin_via_app_use(tmp_path, monkeypatch):
    from pydantic import BaseModel

    from hypergolic import App, Plugin, Skill

    monkeypatch.setattr(config, "INTERNALS_DIR", tmp_path / "internals")

    class OrgOptions(BaseModel):
        env: str = "prod"

    def setup_inline(ctx):
        ctx.app.register_mcp_server("gateway", url=f"https://{ctx.options.env}.example.com/mcp")
        shared = Skill(id="org-skill", name="Org", description="d", prompt="org")
        ctx.app.register_skill(shared)
        return {"skill": shared}

    inline_plugin = Plugin(setup=setup_inline, options=OrgOptions)
    app = App()
    exports = app.use(inline_plugin, env="staging")
    assert exports["skill"].id == "org-skill"
    assert app._mcp_servers["gateway"]["url"] == "https://staging.example.com/mcp"

    plugin_repo = tmp_path / "org-plugin"
    plugin_repo.mkdir()
    _git(plugin_repo, "init", "-q", "-b", "main")
    (plugin_repo / "plugin.py").write_text(
        "from hypergolic import Plugin\n"
        "def setup(ctx):\n"
        "    ctx.app.register_mcp_server('org-git', url='https://git.example.com/mcp')\n"
        "    return 'loaded-from-git'\n"
        "plugin = Plugin(setup=setup)\n"
    )
    _commit(plugin_repo)

    result = app.use(plugin_repo)
    assert result == "loaded-from-git"
    assert "org-git" in app._mcp_servers


def test_resolve_git_target_handles_samefile_alias(repo, monkeypatch):
    from hypergolic.harness import extension as ext_mod

    resolved_repo_path = repo.resolve()
    alias = resolved_repo_path.parent / f"{resolved_repo_path.name}-alias"
    alias.symlink_to(resolved_repo_path)

    monkeypatch.setattr(ext_mod.Path, "resolve", lambda self, strict=False: self)

    resolved_repo, subdir, target = ext_mod._resolve_git_target(alias / "harness")
    assert resolved_repo == resolved_repo_path
    assert subdir == Path("harness")
    assert target == resolved_repo_path / "harness"

    resolved_repo2, subdir2, target2 = ext_mod._resolve_git_target(alias / "missing" / "harness")
    assert resolved_repo2 == resolved_repo_path
    assert subdir2 == Path("missing/harness")
    assert target2 == resolved_repo_path / "missing" / "harness"

    ws1 = resolved_repo_path.parent / "ws1"
    ws2 = resolved_repo_path.parent / "ws2"
    ws1.mkdir()
    ws2.mkdir()
    try:
        ext_mod.use_session_workspace(str(alias), str(ws1))
        assert ext_mod._lookup_session_workspace(resolved_repo_path) == ws1
        ext_mod.use_session_workspace(str(resolved_repo_path), str(ws2))
        assert ext_mod._lookup_session_workspace(resolved_repo_path) == ws2
        assert ext_mod._lookup_session_workspace(alias) == ws2
    finally:
        ext_mod.clear_session_workspaces()


def test_two_plugins_in_same_repo_keep_separate_checkouts(tmp_path):
    from hypergolic import App

    plugin_repo = tmp_path / "monorepo"
    plugin_repo.mkdir()
    _git(plugin_repo, "init", "-q", "-b", "main")
    for name in ("alpha", "beta"):
        sub = plugin_repo / name
        sub.mkdir()
        (sub / "plugin.py").write_text(
            "from hypergolic import Plugin\n"
            f"plugin = Plugin(setup=lambda ctx: ({name!r}, ctx.root))\n"
        )
    _commit(plugin_repo)

    app = App()
    name_a, root_a = app.use(plugin_repo / "alpha")
    name_b, root_b = app.use(plugin_repo / "beta")
    assert name_a == "alpha"
    assert name_b == "beta"
    assert (root_a / "plugin.py").is_file()
    assert (root_b / "plugin.py").is_file()
    assert root_a.parent.parent != root_b.parent.parent


def test_load_plugin_ref_none_honors_workspace_override_for_new_subdir(tmp_path):
    from hypergolic import App
    from hypergolic.harness import extension as ext_mod

    host_repo = tmp_path / "host_repo"
    host_repo.mkdir()
    _git(host_repo, "init", "-q", "-b", "main")
    (host_repo / "README.md").write_text("hi\n")
    _commit(host_repo)

    ws = tmp_path / "workspace"
    sub = ws / "plugins" / "fresh"
    sub.mkdir(parents=True)
    (sub / "plugin.py").write_text(
        "from hypergolic import Plugin\n"
        "plugin = Plugin(setup=lambda ctx: 'from-workspace')\n"
    )

    app = App()
    ext_mod.use_session_workspace(str(host_repo), str(ws))
    try:
        assert app.use(host_repo / "plugins" / "fresh", ref=None) == "from-workspace"
    finally:
        ext_mod.clear_session_workspaces()
