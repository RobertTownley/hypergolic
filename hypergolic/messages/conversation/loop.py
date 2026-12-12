import asyncio
from typing import cast

from anthropic.types import Message, MessageParam, StopReason

from hypergolic.dispatch.lifecycle import (
    CONCLUDE_REMINDER,
    finish_child_turn,
    needs_conclude_reminder,
)
from hypergolic.dispatch.state import has_conclusion, pop_conclusion
from hypergolic.enums import Effort, SessionStatus
from hypergolic.messages.conversation.dispatch import dispatch_stop_reason
from hypergolic.messages.conversation.retry import stream_response
from hypergolic.messages.persistence import (
    load_session_messages,
    persist_agent_message,
    persist_messages,
    wire_agent_message,
)
from hypergolic.messages.truncation import (
    should_truncate,
    truncate_with_summary,
    usage_exceeds_threshold,
)
from hypergolic.messages.turn_compaction import (
    compaction_lock,
    schedule_turn_compaction,
)
from hypergolic.messages.types import BroadcastFn, UserInterrupt
from hypergolic.prompts.blocks import to_system_blocks
from hypergolic.prompts.builder import frozen_prompt_blocks, live_prompt_blocks
from hypergolic.schemas import Session
from hypergolic.sessions import session_rows
from hypergolic.sessions.description.generate import maybe_generate_description
from hypergolic.sessions.status import (
    TERMINAL_STATUSES,
    aget_session_status,
    set_session_status_and_broadcast,
)
from hypergolic.tools.cmd import build_cmd_tool
from hypergolic.tools.handlers import ApprovalCallback
from hypergolic.tools.wire import wire_schemas


async def _persist_initial_message(session_id: str, message: MessageParam | None) -> None:
    async with compaction_lock(session_id):
        if message is not None:
            await persist_messages(session_id=session_id, messages=[message])


async def _refresh_effort(session: Session) -> Session:
    row = await session_rows.afetch(session.id)
    if row is None or row.effort == session.effort:
        return session
    return session.model_copy(update={"effort": cast(Effort | None, row.effort)})


async def create_message(
    session: Session,
    message: MessageParam | None,
    broadcast: BroadcastFn,
    cancel_event: asyncio.Event | None = None,
    approval_callback: ApprovalCallback | None = None,
) -> Message:
    response: Message | None = None
    stop_reason: StopReason | None = None
    messages: list[MessageParam] | None = None

    wire_tools = [build_cmd_tool(session)]
    schemas = wire_schemas(wire_tools)
    tool_display_names = {t.id: t.name for t in wire_tools}

    frozen, _ = await asyncio.gather(
        frozen_prompt_blocks(session, persist=True),
        _persist_initial_message(session.id, message),
    )
    if message is not None:
        await maybe_generate_description(session.id, broadcast)

    def _check_cancelled() -> None:
        if cancel_event and cancel_event.is_set():
            raise UserInterrupt()

    pop_conclusion(session.id)
    reminded = stopped = False
    while True:
        while stop_reason != "end_turn":
            _check_cancelled()
            if response is not None:
                session = await _refresh_effort(session)

            needs_truncation = (
                usage_exceeds_threshold(response.usage)
                if (response is not None and messages is not None)
                else await asyncio.to_thread(should_truncate, session.id)
            )
            if needs_truncation:
                await truncate_with_summary(session, broadcast)
                messages = None

            if messages is None:
                _, messages, live = await asyncio.gather(
                    set_session_status_and_broadcast(
                        session.id, SessionStatus.THINKING, broadcast
                    ),
                    asyncio.to_thread(load_session_messages, session.id),
                    live_prompt_blocks(session),
                )
            else:
                _, live = await asyncio.gather(
                    set_session_status_and_broadcast(
                        session.id, SessionStatus.THINKING, broadcast
                    ),
                    live_prompt_blocks(session),
                )

            prompt = to_system_blocks(frozen, live)

            response = await stream_response(
                None, session, prompt, schemas,
                messages, broadcast, _check_cancelled,
                tool_display_names,
            )

            if response.stop_reason is None:
                raise RuntimeError(
                    f"LLM provider returned a response with no stop_reason (id={response.id!r})"
                )
            stop_reason = response.stop_reason
            message_id = await persist_agent_message(session_id=session.id, message=response)

            appended = await dispatch_stop_reason(
                stop_reason, response, message_id, wire_tools, session, broadcast,
                approval_callback, _check_cancelled, tool_display_names,
            )
            if isinstance(appended, list) and messages is not None:
                messages = [*messages, wire_agent_message(response), *appended]
            else:
                messages = None

            if has_conclusion(session.id):
                break
            if stop_reason == "end_turn" and session.parent_id is None:
                break
            if await aget_session_status(session.id) in TERMINAL_STATUSES:
                stopped = True
                break

        if stopped or reminded or not await needs_conclude_reminder(session):
            break
        reminded = True
        stop_reason = None
        messages = None
        async with compaction_lock(session.id):
            await persist_messages(
                session_id=session.id,
                messages=[{"role": "user", "content": [{"type": "text", "text": CONCLUDE_REMINDER}]}],
            )

    assert response is not None
    if stop_reason == "end_turn" or has_conclusion(session.id):
        schedule_turn_compaction(session, broadcast)
    await finish_child_turn(session.id, session.parent_id, response, broadcast, stopped=stopped)
    return response
