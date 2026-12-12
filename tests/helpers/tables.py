from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import ModuleType
from typing import Any

import pytest

from hypergolic.artifacts import artifact_rows
from hypergolic.db import audit_rows
from hypergolic.db.models import (
    Base,
    DBArtifact,
    DBMessage,
    DBSandbox,
    DBSession,
    DBToolApproval,
    DBToolInvocation,
)
from hypergolic.invocations import invocation_rows
from hypergolic.messages import message_rows
from hypergolic.sandbox.manager import sandbox_rows
from hypergolic.sessions import session_rows
from hypergolic.skills import activation_rows
from hypergolic.workflows import workflow_rows
from tests.helpers.watcher_tables import FakeEventRows, FakeWatchRows

_last_now = datetime.min.replace(tzinfo=UTC)


def _now() -> datetime:
    global _last_now
    _last_now = max(datetime.now(UTC), _last_now + timedelta(microseconds=1))
    return _last_now


def _insert_defaults(row: Base) -> None:
    for col in row.__table__.columns:
        if getattr(row, col.key) is not None or col.default is None:
            continue
        default = col.default
        value = default.arg if default.is_scalar else default.arg(None) if default.is_callable else _now()
        setattr(row, col.key, getattr(value, "value", value))


def _matches(row: Any, criteria: dict[str, Any]) -> bool:
    return all(getattr(row, key) == value for key, value in criteria.items())


class _Fake:
    module: ModuleType
    names: tuple[str, ...]

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in self.names:
            monkeypatch.setattr(self.module, name, getattr(self, name))


class FakeSessionRows(_Fake):
    module, names = session_rows, (
        "insert", "fetch", "find", "afind", "claim_resume_flags", "delete",
        "afetch", "fetch_prompt_blocks", "afetch_prompt_blocks", "update", "aupdate", "atransition",
    )

    def __init__(self) -> None:
        self.by_id: dict[str, DBSession] = {}

    def __getitem__(self, session_id: str) -> DBSession:
        return self.by_id[session_id]

    def insert(self, row: DBSession) -> None:
        _insert_defaults(row)
        self.by_id[row.id] = row

    def fetch(self, session_id: str) -> DBSession | None:
        return self.by_id.get(session_id)

    def find(self, **criteria: Any) -> list[DBSession]:
        return [row for row in self.by_id.values() if _matches(row, criteria)]

    async def afind(self, **criteria: Any) -> list[DBSession]:
        return self.find(**criteria)

    def claim_resume_flags(self) -> list[DBSession]:
        claimed = [row for row in self.by_id.values() if row.resume_pending]
        for row in claimed:
            row.resume_pending = False
        return claimed

    def delete(self, session_id: str) -> None:
        for child in self.find(parent_id=session_id):
            self.delete(child.id)
        self.by_id.pop(session_id, None)

    async def afetch(self, session_id: str) -> DBSession | None:
        return self.fetch(session_id)

    def fetch_prompt_blocks(self, session_id: str) -> list[dict[str, str]] | None:
        row = self.by_id.get(session_id)
        return row.prompt_blocks if row is not None else None

    async def afetch_prompt_blocks(self, session_id: str) -> list[dict[str, str]] | None:
        return self.fetch_prompt_blocks(session_id)

    def update(self, session_id: str, **values: Any) -> None:
        row = self.by_id.get(session_id)
        for key, value in values.items() if row else ():
            setattr(row, key, value)

    async def aupdate(self, session_id: str, **values: Any) -> None:
        self.update(session_id, **values)

    async def atransition(self, session_id: str, from_status: str, **values: Any) -> bool:
        row = self.by_id.get(session_id)
        if row is None or row.status != from_status:
            return False
        self.update(session_id, **values)
        return True


class FakeMessageRows(_Fake):
    module, names = message_rows, ("for_session", "last", "insert", "ainsert", "truncate", "splice")

    def __init__(self) -> None:
        self.rows: list[DBMessage] = []

    def for_session(self, session_id: str) -> list[DBMessage]:
        return sorted((r for r in self.rows if r.session_id == session_id), key=lambda r: (r.sequence, r.id))

    def last(self, session_id: str, role: str | None = None) -> DBMessage | None:
        live = [r for r in self.for_session(session_id) if not r.truncated and role in (None, r.role)]
        return live[-1] if live else None

    def insert(self, *messages: DBMessage) -> None:
        for m in messages:
            if not m.sequence:
                m.sequence = 1 + max((r.sequence for r in self.rows if r.session_id == m.session_id), default=0)
            _insert_defaults(m)
            self.rows.append(m)

    async def ainsert(self, *messages: DBMessage) -> None:
        self.insert(*messages)

    def truncate(self, session_id: str) -> None:
        for r in self.rows:
            if r.session_id == session_id:
                r.truncated = True

    def splice(self, session_id: str, retire_ids: list[str], message: DBMessage) -> None:
        for r in self.rows:
            r.truncated = r.truncated or r.id in retire_ids
            if r.session_id == session_id and r.sequence >= message.sequence:
                r.sequence += 1
        self.insert(message)


class FakeWorkflowRows(_Fake):
    module, names = workflow_rows, ("active", "aactive", "start", "move", "end")

    def __init__(self) -> None:
        self.live: dict[str, tuple[str, str]] = {}

    def seed(self, session_id: str = "s-1", workflow_id: str = "wf-1", state_id: str = "st-1") -> None:
        self.live[session_id] = (workflow_id, state_id)

    def active(self, session_id: str) -> tuple[str, str] | None:
        return self.live.get(session_id)

    async def aactive(self, session_id: str) -> tuple[str, str] | None:
        return self.active(session_id)

    async def start(self, session_id: str, workflow_id: str, state_id: str) -> None:
        self.live[session_id] = (workflow_id, state_id)

    async def move(self, session_id: str, state_id: str) -> None:
        if session_id in self.live:
            self.live[session_id] = (self.live[session_id][0], state_id)

    async def end(self, session_id: str) -> None:
        self.live.pop(session_id, None)


class FakeArtifactRows(_Fake):
    module, names = artifact_rows, ("get", "find", "insert", "add")

    def __init__(self) -> None:
        self.rows: list[DBArtifact] = []

    def insert(self, row: DBArtifact) -> None:
        _insert_defaults(row)
        self.rows.append(row)

    def get(self, artifact_db_id: str) -> DBArtifact | None:
        return next((r for r in self.rows if r.id == artifact_db_id), None)

    def find(
        self, *, newest_first: bool = False, offset: int = 0, limit: int | None = None, **criteria: Any,
    ) -> list[DBArtifact]:
        rows = sorted((r for r in self.rows if _matches(r, criteria)), key=lambda r: r.created_at, reverse=newest_first)
        return rows[offset:None if limit is None else offset + limit]

    async def add(self, row: DBArtifact) -> None:
        self.insert(row)


class FakeSandboxRows(_Fake):
    module, names = sandbox_rows, ("get", "find", "create", "update")

    def __init__(self) -> None:
        self.rows: list[DBSandbox] = []

    async def get(self, session_id: str, tool_id: str) -> DBSandbox | None:
        return next((r for r in self.rows if (r.session_id, r.tool_id) == (session_id, tool_id)), None)

    async def find(self, *, statuses: Collection[str] = (), **criteria: Any) -> list[DBSandbox]:
        return [r for r in self.rows if _matches(r, criteria) and (not statuses or r.status in statuses)]

    async def create(self, session_id: str, tool_id: str, **fields: Any) -> DBSandbox:
        row = DBSandbox(session_id=session_id, tool_id=tool_id, **fields)
        _insert_defaults(row)
        self.rows.append(row)
        return row

    async def update(self, sandbox_id: str, **values: Any) -> None:
        for row in self.rows:
            if row.id == sandbox_id:
                for key, value in values.items():
                    setattr(row, key, value)


@dataclass
class _Activation:
    skill_id: str
    tool_use_id: str | None


class FakeActivationRows(_Fake):
    module, names = activation_rows, ("record", "skill_ids", "askill_ids", "loaded_by")

    def __init__(self, messages: FakeMessageRows | None = None) -> None:
        self.by_session: dict[str, list[_Activation]] = {}
        self.messages = messages

    def _summarized_away(self, session_id: str) -> set[str]:
        rows = self.messages.rows if self.messages else []
        return {
            b["tool_use_id"]
            for r in rows
            if r.session_id == session_id and r.role == "user" and r.truncated
            for b in r.content
            if b.get("type") == "tool_result"
        }

    async def record(self, session_id: str, skill_id: str, tool_use_id: str | None) -> None:
        rows = self.by_session.setdefault(session_id, [])
        existing = next((r for r in rows if r.skill_id == skill_id), None)
        if existing is None:
            rows.append(_Activation(skill_id, tool_use_id))
        else:
            existing.tool_use_id = tool_use_id

    def skill_ids(self, session_id: str) -> list[str]:
        gone = self._summarized_away(session_id)
        return [r.skill_id for r in self.by_session.get(session_id, ()) if r.tool_use_id not in gone]

    async def askill_ids(self, session_id: str) -> list[str]:
        return self.skill_ids(session_id)

    def loaded_by(self, session_id: str, tool_use_ids: Collection[str]) -> list[str]:
        gone = self._summarized_away(session_id)
        return [
            r.skill_id
            for r in self.by_session.get(session_id, ())
            if r.tool_use_id in tool_use_ids and r.tool_use_id not in gone
        ]


class FakeInvocationRows(_Fake):
    module, names = invocation_rows, ("insert", "ainsert", "update_row", "aupdate_row", "nested")

    def __init__(self, audit: FakeAuditRows | None = None) -> None:
        self.by_id: dict[str, DBToolInvocation] = {}
        self.audit = audit

    def _decision(self, invocation_id: str) -> tuple[str | None, str | None]:
        approvals = self.audit.of(DBToolApproval) if self.audit else []
        match = next((a for a in approvals if a.invocation_id == invocation_id), None)
        return (match.decided_by, match.denial_reason) if match else (None, None)

    def insert(self, row: DBToolInvocation) -> None:
        _insert_defaults(row)
        self.by_id[row.id] = row

    async def ainsert(self, row: DBToolInvocation) -> None:
        self.insert(row)

    def update_row(self, invocation_id: str, **values: Any) -> None:
        row = self.by_id.get(invocation_id)
        for key, value in values.items() if row else ():
            setattr(row, key, value)

    async def aupdate_row(self, invocation_id: str, **values: Any) -> None:
        self.update_row(invocation_id, **values)

    def nested(
        self, session_id: str, tool_use_ids: list[str] | None = None,
    ) -> list[tuple[str, DBToolInvocation, str | None, str | None]]:
        rows = sorted(self.by_id.values(), key=lambda r: (r.started_at, r.id))
        out = []
        for row in rows:
            parent = self.by_id.get(row.parent_id) if row.parent_id else None
            if row.session_id == session_id and parent is not None and parent.tool_use_id and (
                tool_use_ids is None or parent.tool_use_id in tool_use_ids
            ):
                out.append((parent.tool_use_id, row, *self._decision(row.id)))
        return out


class FakeAuditRows(_Fake):
    module, names = audit_rows, ("insert",)

    def __init__(self) -> None:
        self.rows: list[Base] = []

    def insert(self, row: Base) -> None:
        self.rows.append(row)

    def of(self, model: type[Base]) -> list[Any]:
        return [r for r in self.rows if isinstance(r, model)]


@dataclass
class MemoryTables:
    sessions: FakeSessionRows = field(default_factory=FakeSessionRows)
    messages: FakeMessageRows = field(default_factory=FakeMessageRows)
    workflows: FakeWorkflowRows = field(default_factory=FakeWorkflowRows)
    artifacts: FakeArtifactRows = field(default_factory=FakeArtifactRows)
    sandboxes: FakeSandboxRows = field(default_factory=FakeSandboxRows)
    activations: FakeActivationRows = field(default_factory=FakeActivationRows)
    audit: FakeAuditRows = field(default_factory=FakeAuditRows)
    invocations: FakeInvocationRows = field(default_factory=FakeInvocationRows)
    watches: FakeWatchRows = field(default_factory=lambda: FakeWatchRows(_insert_defaults))
    events: FakeEventRows = field(default_factory=lambda: FakeEventRows(_insert_defaults))

    def __post_init__(self) -> None:
        self.invocations.audit = self.audit
        self.activations.messages = self.messages

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for fake in vars(self).values():
            fake.install(monkeypatch)
