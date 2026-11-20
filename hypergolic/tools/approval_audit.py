"""The approval-card trail: did the request reach a browser, and was it seen?

Each step is a telemetry event (``approval.<kind>``) and, when the session is
known, a ``approval_events`` row, so "was I ever shown this?" is answerable from
``history`` long after the logs rotate:

- ``requested``: sent to ``sockets`` live browser connections (0 = nobody got it)
- ``displayed``: a browser rendered the card on a visible tab (``surface``)
- ``replied``: the human answered (``approved``, ``wait_s``)
- ``closed``: the card left the queue, answered or not (``outcome``)
"""

from __future__ import annotations

import asyncio
import logging

from hypergolic.db import audit_rows
from hypergolic.db.models import DBApprovalEvent
from hypergolic.telemetry.events import Attr, emit

logger = logging.getLogger(__name__)


async def record(
    kind: str, *, request_id: str, session_id: str | None, tool: str | None = None,
    **detail: Attr,
) -> None:
    emit(f"approval.{kind}", session_id=session_id, tool=tool, request_id=request_id, **detail)
    if not session_id:
        return
    await asyncio.to_thread(_insert, kind, request_id, session_id, tool, detail)


def _insert(
    kind: str, request_id: str, session_id: str, tool: str | None, detail: dict[str, Attr],
) -> None:
    try:
        audit_rows.insert(DBApprovalEvent(
            session_id=session_id, request_id=request_id, tool_name=tool, kind=kind,
            detail={k: v for k, v in detail.items() if v is not None} or None,
        ))
    except Exception:
        logger.exception("Failed to record approval event %s for %s", kind, request_id)
