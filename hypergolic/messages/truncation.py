import asyncio
import logging
from typing import Any

from anthropic.types import MessageParam, TextBlockParam

from hypergolic.config.settings import DEFAULT_TRUNCATE_TOKEN_THRESHOLD
from hypergolic.enums import SessionStatus
from hypergolic.harness.app.state import get_app
from hypergolic.messages import message_rows
from hypergolic.messages.persistence import (
    load_session_messages,
    persist_agent_message,
    persist_messages,
)
from hypergolic.messages.summarization import (
    build_conversation_transcript,
    call_summarization_model,
    extract_summary_text,
)
from hypergolic.messages.types import (
    CONVERSATION_SUMMARY_PREFIX,
    BroadcastEvent,
    BroadcastFn,
)
from hypergolic.schemas import Session
from hypergolic.sessions.status import set_session_status_and_broadcast
from hypergolic.skills import activation_rows
from hypergolic.skills.deactivation import deactivation_note, with_note

logger = logging.getLogger(__name__)


FALLBACK_DIGEST_MAX_CHARS = 20_000

FALLBACK_SUMMARY_HEADER = (
    "Automatic summarization of the earlier conversation failed, so the "
    "history below is a raw transcript tail, not a summary. Older turns are "
    "gone. Re-read any file or command output you need instead of trusting "
    "recollection, and ask the user if the goal is unclear."
)


def _fallback_summary_text(messages: list[MessageParam]) -> str:
    tail: list[str] = []
    remaining = FALLBACK_DIGEST_MAX_CHARS
    for block in reversed(build_conversation_transcript(messages)):
        text = block["text"]
        if len(text) > remaining:
            if remaining > 0:
                tail.append(text[-remaining:])
            break
        tail.append(text)
        remaining -= len(text)
    return "\n\n".join([FALLBACK_SUMMARY_HEADER, *reversed(tail)])


def _get_threshold() -> int:
    try:
        return get_app().truncate_token_threshold
    except RuntimeError:
        return DEFAULT_TRUNCATE_TOKEN_THRESHOLD


def usage_exceeds_threshold(usage: Any) -> bool:
    if usage is None:
        return False
    if isinstance(usage, dict):
        input_tokens = (
            (usage.get("input_tokens") or 0)
            + (usage.get("cache_read_input_tokens") or 0)
            + (usage.get("cache_creation_input_tokens") or 0)
        )
    else:
        input_tokens = (
            (usage.input_tokens or 0)
            + (usage.cache_read_input_tokens or 0)
            + (usage.cache_creation_input_tokens or 0)
        )
    return input_tokens > _get_threshold()


def should_truncate(session_id: str) -> bool:
    row = message_rows.last(session_id, role="assistant")
    if row is None:
        return False
    return usage_exceeds_threshold(row.usage)


def mark_messages_truncated(session_id: str) -> None:
    message_rows.truncate(session_id)


async def truncate_with_summary(
    session: Session, broadcast: BroadcastFn
) -> None:
    logger.info("Summarizing and truncating conversation for session %s", session.id)

    await set_session_status_and_broadcast(
        session.id, SessionStatus.TRUNCATING, broadcast
    )

    messages = await asyncio.to_thread(load_session_messages, session.id)
    if not messages:
        return

    try:
        response = await call_summarization_model(session.model, messages)
    except Exception:
        logger.exception(
            "Summarization failed for session %s; falling back to a raw "
            "transcript tail",
            session.id,
        )
        summary_body = _fallback_summary_text(messages)
    else:
        await persist_agent_message(session_id=session.id, message=response)
        summary_body = extract_summary_text(response)
    summary_text = f"{CONVERSATION_SUMMARY_PREFIX}\n\n{summary_body}"

    loaded = await activation_rows.askill_ids(session.id)
    await asyncio.to_thread(mark_messages_truncated, session.id)
    kept = set(await activation_rows.askill_ids(session.id))
    unloaded = [s for s in loaded if s not in kept]
    summary_text = with_note(summary_text, deactivation_note(session, unloaded))

    summary_message: MessageParam = {
        "role": "user",
        "content": [TextBlockParam(type="text", text=summary_text)],
    }
    await persist_messages(session_id=session.id, messages=[summary_message])

    logger.info("Conversation truncated for session %s", session.id)

    await broadcast(
        BroadcastEvent(
            type="truncated",
            role="system",
            content=[],
            session_id=session.id,
        )
    )
