"""skill_activations: track the loading tool_use instead of a deactivation flag

Revision ID: 0014
Revises: 0013

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM skill_activations")
    op.drop_column("skill_activations", "loaded_sequence")
    op.drop_column("skill_activations", "deactivated_at")
    op.add_column("skill_activations", sa.Column("tool_use_id", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("skill_activations", "tool_use_id")
    op.add_column(
        "skill_activations",
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "skill_activations",
        sa.Column("loaded_sequence", sa.Integer(), nullable=False, server_default="0"),
    )
