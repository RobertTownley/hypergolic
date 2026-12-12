"""db indexes, messages autovacuum, and skill_activations.deactivated_at

Revision ID: 0018
Revises: 0017

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DROPPED_INDEXES = (
    ("ix_skill_activations_session_id", "skill_activations", ["session_id"]),
    ("ix_skill_activations_created_at", "skill_activations", ["created_at"]),
    ("ix_messages_session_id", "messages", ["session_id"]),
    ("ix_tool_approvals_request_id", "tool_approvals", ["request_id"]),
    ("ix_tool_invocations_created_at", "tool_invocations", ["created_at"]),
    ("ix_sandboxes_created_at", "sandboxes", ["created_at"]),
    ("ix_session_workflows_created_at", "session_workflows", ["created_at"]),
    ("ix_artifacts_artifact_id", "artifacts", ["artifact_id"]),
    ("ix_artifacts_created_at", "artifacts", ["created_at"]),
    ("ix_approval_events_created_at", "approval_events", ["created_at"]),
    ("ix_approval_events_request_id", "approval_events", ["request_id"]),
)


def upgrade() -> None:
    op.add_column(
        "skill_activations",
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        r"""
        UPDATE skill_activations sa
        SET deactivated_at = now()
        WHERE sa.tool_use_id IS NOT NULL
          AND EXISTS (
              SELECT 1
              FROM messages m
              CROSS JOIN LATERAL json_array_elements(
                  CASE
                      WHEN json_typeof(m.content) <> 'array' THEN '[]'::json
                      WHEN strpos(m.content::text, '\u0000') > 0 THEN
                          regexp_replace(m.content::text, '(?<!\\)((?:\\\\)*)\\u0000', '\1', 'g')::json
                      ELSE m.content
                  END
              ) AS b(elem)
              WHERE m.session_id = sa.session_id
                AND m.role = 'user'
                AND m.truncated IS TRUE
                AND b.elem->>'type' = 'tool_result'
                AND b.elem->>'tool_use_id' = sa.tool_use_id
          )
        """
    )

    op.create_index(
        op.f("ix_sessions_workspace_path"),
        "sessions",
        ["workspace_path"],
        unique=False,
    )
    op.create_index(
        "ix_sandboxes_active_status",
        "sandboxes",
        ["status", "tool_id"],
        unique=False,
        postgresql_where=sa.text("status <> 'stopped'"),
    )

    for name, table, _cols in _DROPPED_INDEXES:
        op.drop_index(op.f(name), table_name=table)

    op.execute(
        """
        ALTER TABLE messages SET (
            autovacuum_vacuum_scale_factor = 0.02,
            autovacuum_vacuum_insert_scale_factor = 0.05
        )
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE messages RESET (
            autovacuum_vacuum_scale_factor,
            autovacuum_vacuum_insert_scale_factor
        )
        """
    )

    for name, table, cols in reversed(_DROPPED_INDEXES):
        op.create_index(op.f(name), table, cols, unique=False)

    op.drop_index("ix_sandboxes_active_status", table_name="sandboxes")
    op.drop_index(op.f("ix_sessions_workspace_path"), table_name="sessions")
    op.drop_column("skill_activations", "deactivated_at")
