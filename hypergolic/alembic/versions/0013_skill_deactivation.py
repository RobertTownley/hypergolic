"""skill_activations: deactivated_at and loaded_sequence, so compaction can unload a skill

Revision ID: 0013
Revises: 0012

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "skill_activations",
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "skill_activations",
        sa.Column("loaded_sequence", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute("UPDATE skill_activations SET deactivated_at = now()")


def downgrade() -> None:
    op.drop_column("skill_activations", "loaded_sequence")
    op.drop_column("skill_activations", "deactivated_at")
