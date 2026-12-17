from types import SimpleNamespace

import hypergolic.config.settings as settings
from hypergolic.gates.config import gates_for
from hypergolic.gates.model import (
    AgenticReview,
    Check,
    Parallel,
    SandboxRepo,
    UserApproval,
    ValidateHarness,
)
from hypergolic.harness.project import Project


def _app(harness_gates=None):
    return SimpleNamespace(harness_merge_gates=harness_gates)


def _project(gates=None):
    return SimpleNamespace(merge_gates=gates)


def test_default_project_pipeline_gates_app():
    app, project = _app(), _project()
    assert gates_for(app, project, SandboxRepo.APP) == [UserApproval()]


def test_empty_pipeline_means_ungated():
    assert gates_for(_app(), _project([]), SandboxRepo.APP) == []


def test_harness_reads_app_level_config_never_project():
    lax_project = _project([])
    assert gates_for(_app(), lax_project, SandboxRepo.HARNESS) == [
        ValidateHarness(repo=SandboxRepo.HARNESS),
        UserApproval(repo=SandboxRepo.HARNESS),
    ]
    custom = [Check(name="validate", cmd="hg validate", repo=SandboxRepo.HARNESS)]
    assert gates_for(_app(custom), lax_project, SandboxRepo.HARNESS) == [
        ValidateHarness(repo=SandboxRepo.HARNESS),
        *custom,
    ]


def test_harness_empty_config_still_validates():
    assert gates_for(_app([]), _project([]), SandboxRepo.HARNESS) == [
        ValidateHarness(repo=SandboxRepo.HARNESS),
    ]


def test_harness_explicit_validate_gate_is_not_duplicated():
    custom = [
        AgenticReview(repo=SandboxRepo.HARNESS),
        ValidateHarness(repo=SandboxRepo.HARNESS),
    ]
    assert gates_for(_app(custom), _project([]), SandboxRepo.HARNESS) == custom


def test_bare_harness_gates_apply_to_harness():
    """App(harness_merge_gates=[UserApproval()]) must gate /harness, not
    silently filter to an empty pipeline via the bare-gate APP default."""
    assert gates_for(_app([UserApproval()]), _project([]), SandboxRepo.HARNESS) == [
        ValidateHarness(repo=SandboxRepo.HARNESS),
        UserApproval(repo=SandboxRepo.HARNESS),
    ]


def test_harness_project_app_push_uses_harness_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "HARNESS_DIR", tmp_path)
    harness_project = Project(
        id="harness", name="My Harness", description="d", git_root=str(tmp_path), merge_gates=[],
    )
    assert gates_for(_app([AgenticReview(), UserApproval()]), harness_project, SandboxRepo.APP) == [
        ValidateHarness(repo=SandboxRepo.APP),
        AgenticReview(repo=SandboxRepo.APP),
        UserApproval(repo=SandboxRepo.APP),
    ]


def _extension_project(gates):
    project = Project(id="storefront", name="R", description="d", git_root="/tmp", merge_gates=gates)
    project._extension_dir = "harness"
    return project


def test_extension_edits_also_run_harness_gates():
    review = Check(name="validate", cmd="hg validate")
    project = _extension_project([review])
    gates = gates_for(_app([UserApproval()]), project, SandboxRepo.APP, ["harness/tools.py"])
    assert gates == [
        ValidateHarness(repo=SandboxRepo.APP),
        review,
        UserApproval(repo=SandboxRepo.APP),
    ]


def test_edits_outside_extension_use_project_gates_only():
    project = _extension_project([])
    assert gates_for(_app(), project, SandboxRepo.APP, ["harnessy/x.py", "api/app.py"]) == []


def test_harness_checks_are_not_escalated_to_the_app_repo():
    harness = [
        Check(name="validate", cmd="hg validate"),
        Parallel(Check(name="lint", cmd="lint"), AgenticReview()),
        UserApproval(),
    ]
    project = _extension_project([])
    assert gates_for(_app(harness), project, SandboxRepo.APP, ["harness/x.py"]) == [
        ValidateHarness(repo=SandboxRepo.APP),
        AgenticReview(repo=SandboxRepo.APP),
        UserApproval(repo=SandboxRepo.APP),
    ]


def test_harness_gate_already_in_project_pipeline_runs_once():
    project = _extension_project([UserApproval()])
    assert gates_for(_app(), project, SandboxRepo.APP, ["harness/x.py"]) == [
        ValidateHarness(repo=SandboxRepo.APP),
        UserApproval(),
    ]
