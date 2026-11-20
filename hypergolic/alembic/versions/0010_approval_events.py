"""approval_events: requested/displayed/replied/closed trail per approval card

Revision ID: 0010
Revises: 0009

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010"
down_revision: Union[str, Sequence[str], None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "approval_events",
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("request_id", sa.String(), nullable=False),
        sa.Column("tool_name", sa.String(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"],
            name="fk_approval_events_sessions", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("created_at", "session_id", "request_id"):
        op.create_index(op.f(f"ix_approval_events_{col}"), "approval_events", [col], unique=False)


def downgrade() -> None:
    for col in ("request_id", "session_id", "created_at"):
        op.drop_index(op.f(f"ix_approval_events_{col}"), table_name="approval_events")
    op.drop_table("approval_events")
