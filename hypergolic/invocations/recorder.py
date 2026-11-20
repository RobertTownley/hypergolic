from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from hypergolic.commands import approval_bus
from hypergolic.db.models import DBToolInvocation
from hypergolic.db.utils import to_iso_utc
from hypergolic.ids import new_id
from hypergolic.invocations import invocation_rows
from hypergolic.messages.types import BroadcastEvent

logger = logging.getLogger(__name__)

OUTPUT_CAP = 16_384
EVENT_TYPE = "tool_invocation"

RUNNING = "running"
AWAITING_APPROVAL = "awaiting_approval"
OK = "ok"
ERROR = "error"
DENIED = "denied"


@dataclass
class Invocation:
    session_id: str
    tool_name: str
    params: dict[str, Any]
    parent_id: str | None = None
    tool_use_id: str | None = None
    parent_tool_use_id: str | None = None
    id: str = field(default_factory=new_id)
    status: str = RUNNING
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    finished_at: datetime | None = None
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    stdout_size: int = 0
    stderr_size: int = 0
    decided_by: str | None = None
    denial_reason: str | None = None
    persisted: bool = False

    @property
    def is_nested(self) -> bool:
        return self.tool_use_id is None

    def append(self, stream: str, text: str) -> None:
        if stream == "stdout":
            self.stdout_size += len(text)
            self.stdout = (self.stdout + text)[:OUTPUT_CAP]
        else:
            self.stderr_size += len(text)
            self.stderr = (self.stderr + text)[:OUTPUT_CAP]

    def row(self) -> DBToolInvocation:
        return DBToolInvocation(
            id=self.id, session_id=self.session_id, parent_id=self.parent_id,
            tool_use_id=self.tool_use_id, tool_name=self.tool_name, params=self.params,
            status=self.status, exit_code=self.exit_code,
            started_at=self.started_at, finished_at=self.finished_at,
            stdout=self.stdout if self.is_nested else None,
            stderr=self.stderr if self.is_nested else None,
            stdout_size=self.stdout_size if self.is_nested else None,
            stderr_size=self.stderr_size if self.is_nested else None,
        )

    def wire(self) -> dict[str, Any]:
        return wire(self.row(), self.parent_tool_use_id, self.decided_by, self.denial_reason)


def wire(
    row: DBToolInvocation, parent_tool_use_id: str | None,
    decided_by: str | None = None, denial_reason: str | None = None,
) -> dict[str, Any]:
    return {
        "id": row.id,
        "parent_tool_use_id": parent_tool_use_id,
        "tool_name": row.tool_name,
        "params": row.params,
        "status": row.status,
        "exit_code": row.exit_code,
        "started_at": to_iso_utc(row.started_at),
        "finished_at": to_iso_utc(row.finished_at) if row.finished_at else None,
        "stdout": row.stdout or "",
        "stderr": row.stderr or "",
        "stdout_size": row.stdout_size or 0,
        "stderr_size": row.stderr_size or 0,
        "decided_by": decided_by,
        "denial_reason": denial_reason,
    }


_UPDATED = (
    "params", "status", "exit_code", "finished_at", "stdout", "stderr", "stdout_size", "stderr_size",
)


def _save(inv: Invocation) -> None:
    try:
        row = inv.row()
        if inv.persisted:
            invocation_rows.update_row(inv.id, **{k: getattr(row, k) for k in _UPDATED})
        else:
            invocation_rows.insert(row)
            inv.persisted = True
    except Exception:
        logger.exception("Failed to record tool invocation %s (%s)", inv.id, inv.tool_name)


async def _broadcast(inv: Invocation) -> None:
    if not inv.is_nested or inv.parent_tool_use_id is None:
        return
    channel = approval_bus.channel(inv.session_id)
    if channel is None:
        return
    try:
        await channel.broadcast(BroadcastEvent(
            type=EVENT_TYPE, role="system", content=[inv.wire()], session_id=inv.session_id,
        ))
    except Exception:  # noqa: BLE001
        logger.debug("tool_invocation broadcast failed", exc_info=True)


async def begin(inv: Invocation) -> Invocation:
    await asyncio.to_thread(_save, inv)
    await _broadcast(inv)
    return inv


async def awaiting_approval(inv: Invocation) -> None:
    inv.status = AWAITING_APPROVAL
    await asyncio.to_thread(_save, inv)
    await _broadcast(inv)


async def finish(
    inv: Invocation, status: str, exit_code: int | None = None,
    *, decided_by: str | None = None, denial_reason: str | None = None,
) -> None:
    inv.status = status
    inv.exit_code = exit_code
    inv.finished_at = datetime.now(timezone.utc)
    if decided_by is not None:
        inv.decided_by = decided_by
    if denial_reason is not None:
        inv.denial_reason = denial_reason
    await asyncio.to_thread(_save, inv)
    await _broadcast(inv)


def nested_by_tool_use(
    session_id: str, tool_use_ids: list[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for tool_use_id, row, decided_by, denial_reason in invocation_rows.nested(session_id, tool_use_ids):
        out.setdefault(tool_use_id, []).append(wire(row, tool_use_id, decided_by, denial_reason))
    return out


def attach(content: list[dict[str, Any]], nested: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    for block in content:
        if block.get("type") == "tool_result" and block.get("tool_use_id") in nested:
            block["invocations"] = nested[block["tool_use_id"]]
    return content
