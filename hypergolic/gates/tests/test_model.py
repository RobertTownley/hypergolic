import pytest

from hypergolic.gates.model import (
    AgenticReview,
    Check,
    Parallel,
    SandboxRepo,
    UserApproval,
    default_gates,
    default_harness_gates,
    pipeline_for,
)


def test_bare_gate_defaults_to_app():
    gate = UserApproval()
    assert gate.applies_to(SandboxRepo.APP)
    assert not gate.applies_to(SandboxRepo.HARNESS)


def test_repo_accepts_single_value_and_sets():
    assert UserApproval(repo=SandboxRepo.HARNESS).repos == {SandboxRepo.HARNESS}
    both = UserApproval(repo={SandboxRepo.APP, SandboxRepo.HARNESS})
    assert both.applies_to(SandboxRepo.HARNESS)


def test_parallel_children_inherit_group_repo():
    group = Parallel(
        Check(name="t", cmd="true"), repo=SandboxRepo.HARNESS,
    )
    assert group.applies_to(SandboxRepo.HARNESS)
    assert not group.applies_to(SandboxRepo.APP)


def test_parallel_child_contradiction_is_an_error():
    with pytest.raises(ValueError, match="Parallel group"):
        Parallel(
            Check(name="t", cmd="true", repo=SandboxRepo.HARNESS),
            repo=SandboxRepo.APP,
        )


def test_parallel_requires_children():
    with pytest.raises(ValueError):
        Parallel()


def test_pipeline_filters_and_orders():
    gates = [
        Parallel(
            Check(name="tests", cmd="pytest"),
            Check(name="lint", cmd="ruff", repo={SandboxRepo.APP}),
        ),
        AgenticReview(repo={SandboxRepo.APP, SandboxRepo.HARNESS}),
        UserApproval(),
    ]
    app = pipeline_for(gates, SandboxRepo.APP)
    assert [g.label for g in app] == ["parallel", "agentic review", "user approval"]
    harness = pipeline_for(gates, SandboxRepo.HARNESS)
    assert [g.label for g in harness] == ["agentic review"]


def test_pipeline_collapses_single_child_parallel():
    gates = [
        Parallel(
            Check(name="tests", cmd="pytest", repo=SandboxRepo.APP),
            Check(name="harness-only", cmd="x", repo=SandboxRepo.HARNESS),
            repo={SandboxRepo.APP, SandboxRepo.HARNESS},
        ),
    ]
    harness = pipeline_for(gates, SandboxRepo.HARNESS)
    assert len(harness) == 1 and harness[0].label == "harness-only"


def test_pipeline_narrows_children_with_superset_repo_sets():
    both = {SandboxRepo.APP, SandboxRepo.HARNESS}
    gates = [
        Parallel(
            Check(name="tests", cmd="pytest", repo=both),
            Check(name="lint", cmd="ruff", repo=both),
            repo=both,
        ),
    ]
    app = pipeline_for(gates, SandboxRepo.APP)
    assert len(app) == 1 and isinstance(app[0], Parallel)
    assert all(c.repos == {SandboxRepo.APP} for c in app[0].gates)
    collapsed = pipeline_for(
        [Parallel(Check(name="tests", cmd="pytest", repo=both), repo=both)],
        SandboxRepo.HARNESS,
    )
    assert collapsed[0].repos == {SandboxRepo.HARNESS}


def test_defaults():
    assert [g.label for g in default_gates()] == ["user approval"]
    assert default_harness_gates()[0].applies_to(SandboxRepo.HARNESS)
