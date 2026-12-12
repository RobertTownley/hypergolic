"""sessions: rename worktree_* columns to workspace_*

Revision ID: 0017
Revises: 0016

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("path", "branch", "status")


def upgrade() -> None:
    for column in COLUMNS:
        op.alter_column("sessions", f"worktree_{column}", new_column_name=f"workspace_{column}")


def downgrade() -> None:
    for column in COLUMNS:
        op.alter_column("sessions", f"workspace_{column}", new_column_name=f"worktree_{column}")
