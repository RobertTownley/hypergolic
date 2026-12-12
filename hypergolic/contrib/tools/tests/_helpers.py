from __future__ import annotations

from pathlib import Path

from hypergolic.enums import SessionStatus
from tests.conftest import make_project, make_session


def seed_parent_and_child(
    *,
    parent_id: str,
    child_id: str,
    project_path: Path,
    branch: str,
    project_id: str,
    child_role: str = "generalist",
) -> None:
    make_project(project_id, "P", str(project_path))
    make_session(project_id, parent_id)
    make_session(project_id, child_id, parent_id=parent_id, status=SessionStatus.CONCLUDED.value,
                 workspace_branch=branch, base_branch=f"main-{parent_id}", role=child_role)
