"""tool_invocations: every tool call, brokered ones parented on their cmd; approvals point at them

Revision ID: 0011
Revises: 0010

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0011"
down_revision: Union[str, Sequence[str], None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tool_invocations",
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("parent_id", sa.String(), nullable=True),
        sa.Column("tool_use_id", sa.String(), nullable=True),
        sa.Column("tool_name", sa.String(), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stdout", sa.String(), nullable=True),
        sa.Column("stderr", sa.String(), nullable=True),
        sa.Column("stdout_size", sa.Integer(), nullable=True),
        sa.Column("stderr_size", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["session_id"], ["sessions.id"],
            name="fk_tool_invocations_sessions", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["tool_invocations.id"],
            name="fk_tool_invocations_parent", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("created_at", "session_id", "parent_id", "tool_use_id", "tool_name"):
        op.create_index(op.f(f"ix_tool_invocations_{col}"), "tool_invocations", [col], unique=False)

    op.execute("""
        INSERT INTO tool_invocations
            (id, session_id, tool_use_id, tool_name, params, status,
             started_at, finished_at, created_at, updated_at)
        SELECT id, session_id,
               CASE WHEN tool_use_id LIKE 'toolu%' THEN tool_use_id END,
               tool_name, tool_input,
               CASE WHEN approved THEN 'unknown' ELSE 'denied' END,
               created_at, created_at, created_at, updated_at
        FROM tool_approvals
    """)

    op.add_column("tool_approvals", sa.Column("invocation_id", sa.String(), nullable=True))
    op.add_column("tool_approvals", sa.Column("decided_by", sa.String(), nullable=True))
    op.alter_column("tool_approvals", "tool_use_id", new_column_name="request_id")
    op.execute("UPDATE tool_approvals SET invocation_id = id")
    op.create_foreign_key(
        "fk_tool_approvals_invocations", "tool_approvals", "tool_invocations",
        ["invocation_id"], ["id"], ondelete="CASCADE",
    )
    op.drop_index("ix_tool_approvals_tool_use_id", table_name="tool_approvals")
    op.create_index(op.f("ix_tool_approvals_request_id"), "tool_approvals", ["request_id"], unique=False)
    op.create_index(op.f("ix_tool_approvals_invocation_id"), "tool_approvals", ["invocation_id"], unique=False)
    op.drop_column("tool_approvals", "tool_name")
    op.drop_column("tool_approvals", "tool_input")


def downgrade() -> None:
    op.add_column("tool_approvals", sa.Column("tool_name", sa.String(), nullable=True))
    op.add_column("tool_approvals", sa.Column("tool_input", sa.JSON(), nullable=True))
    op.execute("""
        UPDATE tool_approvals a SET tool_name = i.tool_name, tool_input = i.params
        FROM tool_invocations i WHERE i.id = a.invocation_id
    """)
    op.execute("UPDATE tool_approvals SET tool_name = '', tool_input = '{}' WHERE tool_name IS NULL")
    op.alter_column("tool_approvals", "tool_name", nullable=False)
    op.alter_column("tool_approvals", "tool_input", nullable=False)
    op.drop_index(op.f("ix_tool_approvals_invocation_id"), table_name="tool_approvals")
    op.drop_index(op.f("ix_tool_approvals_request_id"), table_name="tool_approvals")
    op.create_index("ix_tool_approvals_tool_use_id", "tool_approvals", ["request_id"], unique=False)
    op.drop_constraint("fk_tool_approvals_invocations", "tool_approvals", type_="foreignkey")
    op.alter_column("tool_approvals", "request_id", new_column_name="tool_use_id")
    op.drop_column("tool_approvals", "decided_by")
    op.drop_column("tool_approvals", "invocation_id")
    for col in ("tool_name", "tool_use_id", "parent_id", "session_id", "created_at"):
        op.drop_index(op.f(f"ix_tool_invocations_{col}"), table_name="tool_invocations")
    op.drop_table("tool_invocations")
