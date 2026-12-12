from datetime import datetime
from typing import Any

from anthropic.types.tool_result_block_param import Content
from sqlalchemy import (
    DDL,
    JSON,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    event,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from hypergolic.db.history_text import FUNCTIONS
from hypergolic.enums import (
    SessionStatus,
    WorkflowOutcome,
)
from hypergolic.ids import new_id
from hypergolic.json_types import JsonObject


class Base(DeclarativeBase):
    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        nullable=False,
        default=new_id,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False
    )


class DBSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        Index("ix_sessions_created_at", "created_at"),
    )

    model: Mapped[str] = mapped_column(String, nullable=False)
    effort: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    role: Mapped[str] = mapped_column(String, nullable=False, default="generalist")
    status: Mapped[SessionStatus] = mapped_column(
        String, nullable=False, default=SessionStatus.IDLE
    )
    project_id: Mapped[str] = mapped_column(
        String, nullable=False, index=True
    )
    parent_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_sessions_parent", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    dispatch_prompt: Mapped[str | None] = mapped_column(String, nullable=True)
    conducted_by: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    description: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    conclusion_rating: Mapped[int | None] = mapped_column(nullable=True, default=None)
    conclusion_feedback: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    concluded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    workspace_path: Mapped[str] = mapped_column(String, nullable=False, index=True)
    base_branch: Mapped[str] = mapped_column(String, nullable=False)
    # Nulled at conclusion: branch when merged/discarded, status when the
    # workspace is torn down. See clear_session_workspace_fields.
    workspace_branch: Mapped[str | None] = mapped_column(String, nullable=True)
    workspace_status: Mapped[str | None] = mapped_column(String, nullable=True)
    resume_pending: Mapped[bool] = mapped_column(
        default=False, nullable=False, server_default="0"
    )
    consecutive_auto_turns: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, server_default="0"
    )
    # 'cli' for headless `hypergolic run` sessions; NULL for UI-driven ones.
    origin: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    # Explicit per-slot sha pins ({app|harness: sha}) and the resolved
    # sha of every slot at creation; the latter makes the session replayable.
    repo_pins: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True, default=None)
    repo_shas: Mapped[dict[str, str | None] | None] = mapped_column(JSON, nullable=True, default=None)
    app_overrides: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True, default=None)
    # Frozen at the first turn ([{source, text}]): any byte of system-prompt
    # drift invalidates the whole cached prefix.
    prompt_blocks: Mapped[list[dict[str, str]] | None] = mapped_column(
        JSON, nullable=True, default=None, deferred=True
    )


class DBMessage(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_created_at", "created_at"),
        Index("ix_messages_session_sequence", "session_id", "sequence"),
    )

    content: Mapped[list[Content]] = mapped_column(JSON, nullable=False)
    sequence: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_messages_sessions", ondelete="CASCADE"),
        nullable=False,
    )
    model: Mapped[str] = mapped_column(String, nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[str] = mapped_column(String, nullable=False)
    stop_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    stop_sequence: Mapped[str | None] = mapped_column(String, nullable=True)
    usage: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    truncated: Mapped[bool] = mapped_column(default=False, nullable=False)
    search_tsv: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed("history_tsv_v2(content)", persisted=True), deferred=True
    )
    __mapper_args__ = {"eager_defaults": False}


event.listen(DBMessage.__table__, "before_create", DDL(FUNCTIONS.replace("%", "%%")))

MESSAGE_ORDER = (DBMessage.sequence, DBMessage.id)
MESSAGE_ORDER_DESC = (DBMessage.sequence.desc(), DBMessage.id.desc())


class DBSessionWorkflow(Base):
    __tablename__ = "session_workflows"

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey(
            "sessions.id", name="fk_session_workflows_sessions", ondelete="CASCADE"
        ),
        nullable=False,
        index=True,
    )
    workflow_id: Mapped[str] = mapped_column(String, nullable=False)
    current_state_id: Mapped[str] = mapped_column(String, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )


class DBSkillActivation(Base):
    """A skill the agent has `activate_skill`ed in this session.

    The activation's text lives in the tool_result for ``tool_use_id``. The
    skill counts as loaded until that tool_result is truncated, so compaction
    and truncation unload it in the same write that drops its text. One row
    per (session, skill): reactivation points the row at the new tool_use.
    """

    __tablename__ = "skill_activations"
    __table_args__ = (
        UniqueConstraint("session_id", "skill_id", name="uq_skill_activations_session_skill"),
    )

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey(
            "sessions.id", name="fk_skill_activations_sessions", ondelete="CASCADE"
        ),
        nullable=False,
    )
    skill_id: Mapped[str] = mapped_column(String, nullable=False)
    tool_use_id: Mapped[str | None] = mapped_column(String, nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )


class DBArtifact(Base):
    __tablename__ = "artifacts"

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_artifacts_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_id: Mapped[str] = mapped_column(String, nullable=False)
    state_id: Mapped[str] = mapped_column(String, nullable=False)
    outcome: Mapped[WorkflowOutcome] = mapped_column(String, nullable=False)
    artifact_id: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[JsonObject] = mapped_column(JSON, nullable=False)


class DBError(Base):
    __tablename__ = "errors"
    __table_args__ = (
        Index("ix_errors_created_at", "created_at"),
    )

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_errors_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    error_type: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(String, nullable=False)
    traceback: Mapped[str | None] = mapped_column(String, nullable=True)


class DBSandbox(Base):
    __tablename__ = "sandboxes"
    __table_args__ = (
        Index(
            "ix_sandboxes_active_status",
            "status",
            "tool_id",
            postgresql_where=text("status <> 'stopped'"),
        ),
    )

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_sandboxes_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tool_id: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    compose_project: Mapped[str | None] = mapped_column(String, nullable=True)
    config_path: Mapped[str] = mapped_column(String, nullable=False)
    config_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    port_map: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)


class DBToolApproval(Base):
    __tablename__ = "tool_approvals"
    __table_args__ = (
        Index("ix_tool_approvals_created_at", "created_at"),
    )

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_tool_approvals_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invocation_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("tool_invocations.id", name="fk_tool_approvals_invocations", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    request_id: Mapped[str] = mapped_column(String, nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String, nullable=True)
    approved: Mapped[bool] = mapped_column(nullable=False)
    denial_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    annotations: Mapped[list[dict[str, str]] | None] = mapped_column(JSON, nullable=True)


class DBToolInvocation(Base):
    __tablename__ = "tool_invocations"

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_tool_invocations_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("tool_invocations.id", name="fk_tool_invocations_parent", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    tool_use_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    tool_name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stdout: Mapped[str | None] = mapped_column(String, nullable=True)
    stderr: Mapped[str | None] = mapped_column(String, nullable=True)
    stdout_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stderr_size: Mapped[int | None] = mapped_column(Integer, nullable=True)


class DBApprovalEvent(Base):
    """One step in an approval card's life: requested, displayed, replied, closed.

    ``tool_approvals`` holds only the decision; this is the trail that shows
    whether the card reached a browser and was on screen before it was answered.
    """

    __tablename__ = "approval_events"

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_approval_events_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    request_id: Mapped[str] = mapped_column(String, nullable=False)
    tool_name: Mapped[str | None] = mapped_column(String, nullable=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class DBSessionWatch(Base):
    __tablename__ = "session_watches"
    __table_args__ = (
        UniqueConstraint("session_id", "watcher_id", "watch_key", name="uq_session_watches_target"),
        Index(
            "ix_session_watches_due",
            "status",
            "next_check_at",
            postgresql_where=text("status = 'active'"),
        ),
    )

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_session_watches_sessions", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    watcher_id: Mapped[str] = mapped_column(String, nullable=False)
    watch_key: Mapped[str] = mapped_column(String, nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    state: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True, default=None)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    next_check_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=func.now()
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    consecutive_errors: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    last_error: Mapped[str | None] = mapped_column(String, nullable=True, default=None)


class DBSessionEvent(Base):
    __tablename__ = "session_events"
    __table_args__ = (
        Index("ix_session_events_session_status", "session_id", "status"),
    )

    session_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("sessions.id", name="fk_session_events_sessions", ondelete="CASCADE"),
        nullable=False,
    )
    watch_id: Mapped[str | None] = mapped_column(
        String,
        ForeignKey("session_watches.id", name="fk_session_events_watches", ondelete="SET NULL"),
        nullable=True,
    )
    watcher_id: Mapped[str] = mapped_column(String, nullable=False)
    watcher_name: Mapped[str] = mapped_column(String, nullable=False)
    watch_key: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    body: Mapped[str] = mapped_column(String, nullable=False)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True, default=None)
    prompt: Mapped[str | None] = mapped_column(String, nullable=True, default=None)
    status: Mapped[str] = mapped_column(String, nullable=False, default="queued")


@event.listens_for(DBMessage, "before_insert")
def _assign_message_sequence(mapper, connection, target: DBMessage) -> None:
    """Assign a per-session, monotonically increasing sequence at insert time.

    Message order is defined by this sequence rather than ``created_at`` (which
    only has second granularity); within one wall-clock second several messages
    may be persisted, and ordering by timestamp alone is non-deterministic.
    """
    if getattr(target, "sequence", None):
        return
    next_seq = connection.execute(
        select(func.coalesce(func.max(DBMessage.sequence), 0) + 1).where(
            DBMessage.session_id == target.session_id
        )
    ).scalar_one()
    target.sequence = next_seq
