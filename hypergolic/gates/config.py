"""Resolving which gates a land request must pass."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import hypergolic.config.settings as settings
from hypergolic.gates.model import (
    Check,
    Gate,
    Parallel,
    SandboxRepo,
    ValidateHarness,
    default_gates,
    default_harness_gates,
    pipeline_for,
)

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App
    from hypergolic.harness.project import Project


def is_harness_project(project: Project) -> bool:
    """True when *project* points at the user's harness repo (~/.hypergolic)."""
    git_root = getattr(project, "git_root", None)
    if not git_root:
        return False
    try:
        return Path(git_root).expanduser().resolve() == settings.HARNESS_DIR.resolve()
    except OSError:
        return False


def gates_for(
    app: App, project: Project, repo: SandboxRepo, touched: Sequence[str] = (),
) -> list[Gate]:
    """The ordered pipeline for a push to *repo*.

    /app reads the project's ``merge_gates``; /harness (and /app pushes on the
    harness project itself) reads the app-level pipeline only, so no project's
    laxity ungates config edits. Every harness pipeline starts with
    :class:`ValidateHarness`. An /app push that *touched* the project's
    extension directory also runs the harness pipeline, minus its ``Check``
    gates, with :class:`ValidateHarness` first.
    """
    if repo is SandboxRepo.HARNESS:
        return _harness_pipeline(app)
    if is_harness_project(project):
        rescoped = [_rescope_to_app(g) for g in _harness_pipeline(app)]
        return [g for g in rescoped if g is not None]
    declared = project.merge_gates
    gates = pipeline_for(declared if declared is not None else default_gates(), repo)
    if touched and _touches_extension(project, touched):
        present = [_rescope_to_app(g) for g in gates]
        escalated = [
            g for g in (_rescope_to_app(g) for g in _harness_pipeline(app))
            if g is not None and g not in present
        ]
        lead = [g for g in escalated if isinstance(g, ValidateHarness)]
        tail = [g for g in escalated if not isinstance(g, ValidateHarness)]
        gates = [*lead, *gates, *tail]
    return gates


def _harness_pipeline(app: App) -> list[Gate]:
    declared: list[Gate] | None = app.harness_merge_gates
    if declared is None:
        gates = pipeline_for(default_harness_gates(), SandboxRepo.HARNESS)
    else:
        scoped = [
            g.model_copy(update={"repo": frozenset({SandboxRepo.HARNESS})}) if g.repo is None else g
            for g in declared
        ]
        gates = pipeline_for(scoped, SandboxRepo.HARNESS)
    if not any(isinstance(g, ValidateHarness) for g in gates):
        gates = [ValidateHarness(repo=SandboxRepo.HARNESS), *gates]
    return gates


def _touches_extension(project: Project, touched: Sequence[str]) -> bool:
    root = project.extension_dir
    if root is None:
        return False
    prefix = root.rstrip("/") + "/"
    return any(path == root or path.startswith(prefix) for path in touched)


def _rescope_to_app(gate: Gate) -> Gate | None:
    app_only = frozenset({SandboxRepo.APP})
    if isinstance(gate, Check):
        return None
    if isinstance(gate, Parallel):
        kids = [c.model_copy(update={"repo": app_only}) for c in gate.gates if not isinstance(c, Check)]
        if not kids:
            return None
        return kids[0] if len(kids) == 1 else Parallel(*kids, repo=app_only)
    return gate.model_copy(update={"repo": app_only})
