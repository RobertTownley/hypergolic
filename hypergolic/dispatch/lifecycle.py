"""Lifecycle hooks: end-of-turn conclusion, fail, cancel, sandbox cleanup."""
from __future__ import annotations

import asyncio
import logging
from typing import cast

from anthropic.types import Message, TextBlock

from hypergolic.dispatch.conclude import (
    BranchPreservationError,
    set_concluded_at,
    teardown_workspace_at_conclude,
)
from hypergolic.dispatch.state import (
    DispatchOutcome,
    DispatchResult,
    _child_to_parent,
    _finalize_on_auto_conclude,
    _pending_dispatches,
    has_conclusion,
    pop_conclusion,
    resolve_dispatch,
)
from hypergolic.enums import SessionStatus
from hypergolic.git.harness_repo import remove_session_workspaces
from hypergolic.git.workspace_lifecycle import schedule_teardown
from hypergolic.messages.types import BroadcastEvent, BroadcastFn
from hypergolic.pins.runtime import release_harness_snapshots
from hypergolic.sandbox.manager.lifecycle import schedule_session_sandbox_cleanup
from hypergolic.schemas import Session
from hypergolic.sessions.operations import (
    clear_session_workspace_fields,
    load_conducted_by,
    load_session,
)
from hypergolic.sessions.status import (
    set_session_status,
    set_session_status_and_broadcast,
)

logger = logging.getLogger(__name__)


def _extract_final_text(response: Message) -> str:
    parts = []
    for block in response.content:
        if isinstance(block, TextBlock):
            parts.append(block.text)
    return "\n".join(parts) if parts else "<no text content>"


CONCLUDE_REMINDER = (
    "You ended your turn without calling `conclude`. Call `conclude` now with your result."
)


async def needs_conclude_reminder(session: Session) -> bool:
    if not session.is_dispatched() or has_conclusion(session.id):
        return False
    future = _pending_dispatches.get(session.id)
    if future is None or future.done():
        return False
    return await asyncio.to_thread(load_conducted_by, session.id) != session.parent_id


def _failed_to_conclude(session_id: str) -> str:
    return (
        "Error: Child session failed to conclude. Complete message and tool contents "
        f"for session {session_id} can be viewed with the history tool"
    )


def _stopped_before_concluding(session_id: str) -> str:
    return (
        f"Child session {session_id} was stopped before it concluded. Complete message and "
        "tool contents can be viewed with the history tool"
    )


async def finish_child_turn(
    session_id: str,
    parent_id: str | None,
    response: Message,
    broadcast: BroadcastFn,
    *,
    stopped: bool = False,
) -> bool:
    conclusion = pop_conclusion(session_id)
    if not parent_id:
        return False
    future = _pending_dispatches.get(session_id)
    if not future or future.done():
        return False

    final_text = _extract_final_text(response)
    try:
        conducted = await asyncio.to_thread(load_conducted_by, session_id) == parent_id
    except Exception:
        conducted = False

    output = conclusion.data if conclusion is not None else None
    outcome: DispatchOutcome
    if conducted:
        finalize = False
        outcome = "ended_turn"
        text = conclusion.render() if conclusion is not None else final_text
        auto_concluded = True
    elif conclusion is None and stopped:
        finalize = False
        outcome = "interrupted"
        text = _stopped_before_concluding(session_id)
        auto_concluded = True
    elif conclusion is None:
        finalize = True
        outcome = "error"
        text = _failed_to_conclude(session_id)
        auto_concluded = True
    else:
        finalize = conclusion.terminal or (session_id in _finalize_on_auto_conclude)
        outcome = cast(DispatchOutcome, conclusion.status) if conclusion.terminal else "ended_turn"
        text = conclusion.render()
        auto_concluded = not conclusion.terminal

    logger.info(
        "Child session %s ended turn (parent: %s, outcome: %s, finalize: %s)",
        session_id, parent_id, outcome, finalize,
    )

    surviving_branch = (
        await _teardown_for_auto_conclude(session_id, broadcast) if finalize else None
    )

    resolved = resolve_dispatch(
        session_id,
        DispatchResult(
            outcome=outcome,
            conclusion=text,
            auto_concluded=auto_concluded,
            reply_text=final_text,
            output=output,
            workspace_branch=surviving_branch,
            conducted=conducted,
        ),
    )
    if not resolved or not finalize:
        return resolved

    await set_session_status_and_broadcast(session_id, SessionStatus.CONCLUDED, broadcast)
    await asyncio.to_thread(set_concluded_at, session_id)
    schedule_session_sandbox_cleanup(session_id)
    await asyncio.to_thread(release_harness_snapshots, session_id)
    await broadcast(BroadcastEvent(
        type="dispatch_concluded",
        role="system",
        content=[],
        session_id=session_id,
    ))
    return True


async def _teardown_for_auto_conclude(
    session_id: str,
    broadcast: BroadcastFn | None = None,
) -> str | None:
    """Workspace and child teardown when finalizing a child turn; never raises."""
    from hypergolic.dispatch.child_end import drop_child_refs, end_children

    try:
        session = await asyncio.to_thread(load_session, session_id)
    except Exception:
        logger.warning(
            "Could not load session %s for turn teardown",
            session_id, exc_info=True,
        )
        return None

    try:
        try:
            surviving_branch = await teardown_workspace_at_conclude(
                session, delete_workspace=True, delete_branch_flag=False,
            )
        except BranchPreservationError:
            logger.error(
                "Could not preserve session branch during teardown of %s; "
                "its committed work survives only in session history",
                session_id, exc_info=True,
            )
            surviving_branch = None
    except Exception:
        logger.warning(
            "Workspace teardown failed during teardown of %s",
            session_id, exc_info=True,
        )
        surviving_branch = session.workspace_branch
    finally:
        await asyncio.to_thread(remove_session_workspaces, session_id)

    try:
        if broadcast is not None:
            await end_children(session.id, broadcast)
        if session.parent_id:
            await asyncio.to_thread(drop_child_refs, session, keep_branch=True)
    except Exception:
        logger.warning(
            "Child cleanup failed during teardown of %s",
            session_id, exc_info=True,
        )

    return surviving_branch


def fail_dispatch_if_child(session_id: str, error_detail: str, broadcast: BroadcastFn) -> bool:
    """Fail the parent's dispatch of *session_id*, then end the child the way
    ``dispatch --conclude`` does (workspace, host refs, unused pin branch),
    keeping its ERROR status. A conducted child stays live for ``evaluate --reply``."""
    from hypergolic.dispatch.child_end import end_child  # cycle

    parent_id = _child_to_parent.get(session_id)
    if not parent_id:
        return False
    pop_conclusion(session_id)
    conclusion = f"Child session ({session_id}) failed with error: {error_detail}"
    logger.warning("Failing child dispatch %s (parent: %s): %s", session_id, parent_id, error_detail)
    resolved = resolve_dispatch(session_id, DispatchResult(outcome="error", conclusion=conclusion))
    if load_conducted_by(session_id) == parent_id:
        return resolved
    task = asyncio.get_running_loop().create_task(
        end_child(session_id, broadcast, status=SessionStatus.ERROR),
    )
    _cleanup_tasks.add(task)
    task.add_done_callback(_cleanup_tasks.discard)
    return resolved


_cleanup_tasks: set[asyncio.Task[None]] = set()


async def cancel_child_dispatches(parent_session_id: str) -> None:
    children_to_cancel = [
        child_id for child_id, parent_id in _child_to_parent.items()
        if parent_id == parent_session_id
    ]
    for child_id in children_to_cancel:
        future = _pending_dispatches.pop(child_id, None)
        if future and not future.done():
            future.set_result(DispatchResult(outcome="suppressed", conclusion="Parent session was interrupted"))
        _child_to_parent.pop(child_id, None)
        await asyncio.to_thread(set_session_status, child_id, SessionStatus.INTERRUPTED)
        try:
            await _teardown_child_workspace(child_id)
        except Exception:
            logger.warning(
                "Unexpected error tearing down workspace for child %s",
                child_id, exc_info=True,
            )
        schedule_session_sandbox_cleanup(child_id)
        logger.info("Interrupted child session %s (parent: %s)", child_id, parent_session_id)


async def _teardown_child_workspace(child_session_id: str) -> None:
    """Force-remove a child session's workspace + branch on parent interrupt."""
    try:
        session = await asyncio.to_thread(load_session, child_session_id)
    except Exception:
        logger.warning(
            "Could not load child session %s for workspace teardown",
            child_session_id, exc_info=True,
        )
        return

    try:
        await asyncio.to_thread(
            clear_session_workspace_fields, child_session_id, clear_branch=True
        )
    except Exception:
        logger.warning(
            "Failed to clear workspace fields for child %s",
            child_session_id, exc_info=True,
        )

    try:
        from hypergolic.dispatch.child_end import (
            drop_child_refs,  # cycle: child_end -> conclude
        )

        await asyncio.to_thread(drop_child_refs, session, keep_branch=False)
        schedule_teardown(
            session_id=child_session_id, workspace_path=session.workspace_path,
        )
    except Exception:
        logger.warning(
            "Workspace teardown scheduling failed for interrupted child %s",
            child_session_id, exc_info=True,
        )


