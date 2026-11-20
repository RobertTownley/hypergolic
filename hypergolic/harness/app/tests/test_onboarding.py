"""Tests for hypergolic.harness.app.onboarding."""



from hypergolic.harness.app.onboarding import (
    get_builtin_harness_project,
    harness_prompt_fn,
)
from hypergolic.harness.app.core import App
from hypergolic.harness.project import Project
from hypergolic.harness.app.onboarding import PROMPTS_DIR


def test_get_builtin_harness_project_returns_project():
    proj = get_builtin_harness_project()
    assert isinstance(proj, Project)
    assert proj.id == "harness"
    assert proj.name == "My Harness"
    assert ".hypergolic" in proj.git_root


def test_get_builtin_harness_project_has_prompt_fn():
    proj = get_builtin_harness_project()
    assert proj.prompt_fn is not None
    assert callable(proj.prompt_fn)


def test_get_builtin_harness_project_prompt_fn_is_harness_prompt_fn():
    proj = get_builtin_harness_project()
    assert proj.prompt_fn is harness_prompt_fn


def test_get_builtin_harness_project_description_mentions_configuration():
    proj = get_builtin_harness_project()
    assert "harness" in proj.description.lower() or "configuration" in proj.description.lower()


def test_prompts_dir_resolves_to_packaged_prompts():
    """Built-in harness prompts ship with the package; the un-patched
    PROMPTS_DIR must point at real, existing files (they are no longer copied
    into ~/.hypergolic). Guards against regressing to the old contrib-copy path."""

    assert (PROMPTS_DIR / "onboarding.md").is_file()
    assert (PROMPTS_DIR / "harness.md").is_file()


def test_harness_prompt_fn_reads_real_packaged_prompt():
    """With no patching, an onboarding app gets non-empty prompt content read
    straight from the package."""
    app = App()
    result = harness_prompt_fn(app)
    assert result != ""
