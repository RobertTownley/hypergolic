"""session_watches, session_events, and sessions.consecutive_auto_turns

Revision ID: 0020
Revises: 0019

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("consecutive_auto_turns", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "session_watches",
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("watcher_id", sa.String(), nullable=False),
        sa.Column("watch_key", sa.String(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consecutive_errors", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"],
            name="fk_session_watches_sessions", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "watcher_id", "watch_key", name="uq_session_watches_target"),
    )
    op.create_index(op.f("ix_session_watches_session_id"), "session_watches", ["session_id"], unique=False)
    op.create_index(
        "ix_session_watches_due",
        "session_watches",
        ["status", "next_check_at"],
        unique=False,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "session_events",
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("watch_id", sa.String(), nullable=True),
        sa.Column("watcher_id", sa.String(), nullable=False),
        sa.Column("watcher_name", sa.String(), nullable=False),
        sa.Column("watch_key", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("body", sa.String(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=True),
        sa.Column("prompt", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"],
            name="fk_session_events_sessions", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["watch_id"], ["session_watches.id"],
            name="fk_session_events_watches", ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_session_events_session_status",
        "session_events",
        ["session_id", "status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_session_events_session_status", table_name="session_events")
    op.drop_table("session_events")
    op.drop_index("ix_session_watches_due", table_name="session_watches")
    op.drop_index(op.f("ix_session_watches_session_id"), table_name="session_watches")
    op.drop_table("session_watches")
    op.drop_column("sessions", "consecutive_auto_turns")
