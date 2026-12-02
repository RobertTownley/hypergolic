"""sessions.repo_pins + repo_shas: pinned and resolved per-slot shas

Revision ID: 0003
Revises: 0002

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("repo_pins", sa.JSON(), nullable=True))
    op.add_column("sessions", sa.Column("repo_shas", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("sessions", "repo_shas")
    op.drop_column("sessions", "repo_pins")
