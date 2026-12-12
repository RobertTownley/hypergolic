"""Shared dispatch state: the pending-future registry and turn runner."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from anthropic.types import MessageParam

from hypergolic.harness.primitives.conclusion import Conclusion

TurnRunnerFn = Callable[[str, MessageParam | None], Any]

DispatchOutcome = Literal[
    "success", "failure", "suppressed", "error", "interrupted", "ended_turn", "started",
    "awaiting_approval",
]


@dataclass
class DispatchResult:
    outcome: DispatchOutcome
    conclusion: str
    merge_ready: bool = False
    workspace_branch: str | None = None
    child_session_id: str | None = None
    auto_concluded: bool = False
    reply_text: str | None = None  # the child's final message text that turn
    output: dict[str, Any] | None = None  # the child's validated `conclude` input
    conducted: bool = False


_pending_dispatches: dict[str, asyncio.Future[DispatchResult]] = {}
_child_to_parent: dict[str, str] = {}
# Children whose end of turn without conclude finalizes them (internal
# callers that cannot reply). Every other child stays live instead.
_finalize_on_auto_conclude: set[str] = set()
_turn_runner: TurnRunnerFn | None = None
_conclusions: dict[str, Conclusion] = {}


def record_conclusion(session_id: str, conclusion: Conclusion) -> None:
    _conclusions[session_id] = conclusion


def has_conclusion(session_id: str) -> bool:
    return session_id in _conclusions


def pop_conclusion(session_id: str) -> Conclusion | None:
    return _conclusions.pop(session_id, None)


def register_turn_runner(runner: TurnRunnerFn) -> None:
    global _turn_runner
    _turn_runner = runner


def resolve_dispatch(session_id: str, result: DispatchResult) -> bool:
    """Hand the child's result to its waiting dispatch.

    A child that delegates approvals keeps its entry: its parent may be between
    an early return and ``dispatch --resume``, and the resumed wait must still
    find the result. That wait releases the entry.
    """
    from hypergolic.tools.approval_delegate import inbox_for

    future = _pending_dispatches.get(session_id)
    if future is None or future.done():
        return False
    future.set_result(result)
    if inbox_for(session_id) is None:
        _pending_dispatches.pop(session_id, None)
        _child_to_parent.pop(session_id, None)
        _finalize_on_auto_conclude.discard(session_id)
    return True
