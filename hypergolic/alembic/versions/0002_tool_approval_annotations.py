"""tool_approvals.annotations: persist denial annotations

Revision ID: 0002
Revises: 0001

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tool_approvals", sa.Column("annotations", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("tool_approvals", "annotations")
