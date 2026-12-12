import logging
from typing import Any, Literal, cast

from anthropic.types import Message, MessageParam
from pydantic import BaseModel

from hypergolic.db.models import DBMessage
from hypergolic.ids import new_id
from hypergolic.messages import message_rows
from hypergolic.messages.repair import (
    _stub_empty_content,
    repair_message_sequence,
    sanitize_tool_input,
)
from hypergolic.messages.types import (
    ARTIFACT_MESSAGE_PREFIX,
    CONVERSATION_SUMMARY_PREFIX,
    EXCLUDED_CONTENT_FIELDS,
    EXCLUDED_FIELDS,
    TURN_SUMMARY_PREFIX,
    UNSUMMARIZED_CONTENT_PREFIX,
)

logger = logging.getLogger(__name__)


def strip_excluded_fields(content: list[Any]) -> list[Any]:
    return [
        {k: v for k, v in block.items() if k not in EXCLUDED_CONTENT_FIELDS}
        if isinstance(block, dict)
        else block
        for block in content
    ]


_SYNTHESIZED_USER_PREFIXES = (
    CONVERSATION_SUMMARY_PREFIX,
    TURN_SUMMARY_PREFIX,
    UNSUMMARIZED_CONTENT_PREFIX,
    ARTIFACT_MESSAGE_PREFIX,
)


def is_user_authored(content: list[Any]) -> bool:
    has_content = False
    for block in content:
        btype = block.get("type")
        if btype == "tool_result":
            return False
        if btype == "text":
            if block.get("text", "").startswith(_SYNTHESIZED_USER_PREFIXES):
                return False
            has_content = True
        elif btype in ("image", "document"):
            has_content = True
    return has_content


def _project_survivors(
    rows: list[DBMessage],
) -> tuple[list[MessageParam], list[str | None]]:
    messages: list[MessageParam] = []
    message_ids: list[str | None] = []
    dropped_span = False
    prev_was_event = False
    for row in rows:
        if row.truncated and not (row.role == "user" and is_user_authored(row.content)):
            dropped_span = True
            continue
        is_event = row.role == "event"
        wire_role: Literal["user", "assistant", "system"] = (
            "user" if is_event else cast(Literal["user", "assistant", "system"], row.role)
        )
        content = strip_excluded_fields(row.content)
        if (
            wire_role == "user"
            and messages
            and messages[-1]["role"] == "user"
            and (dropped_span or is_event or prev_was_event)
        ):
            merged = [*cast(list[Any], messages[-1]["content"]), *content]
            messages[-1] = cast(MessageParam, {"role": "user", "content": merged})
        else:
            messages.append(
                cast(
                    MessageParam,
                    {
                        "role": wire_role,
                        "content": content,
                    },
                )
            )
            message_ids.append(row.id)
        dropped_span = False
        prev_was_event = is_event
    return messages, message_ids


def load_session_messages(session_id: str) -> list[MessageParam]:
    messages, message_ids = _project_survivors(message_rows.for_session(session_id))
    return repair_message_sequence(messages, session_id=session_id, message_ids=message_ids)


async def persist_agent_message(session_id: str, message: Message) -> str:
    content = _serialize_agent_content(message)
    usage = message.usage.model_dump(mode="json") if message.usage else None
    db_message = DBMessage(
        id=new_id(),
        session_id=session_id,
        content=content,
        model=message.model,
        provider_message_id=message.id,
        role=message.role,
        stop_reason=message.stop_reason,
        stop_sequence=message.stop_sequence,
        usage=usage,
    )
    await message_rows.ainsert(db_message)
    return db_message.id


def _serialize_agent_content(message: Message) -> list[Any]:
    content = []
    for block in message.content:
        if isinstance(block, BaseModel):
            dumped = block.model_dump(mode="json", exclude=EXCLUDED_FIELDS)
            if dumped.get("type") == "tool_use" and isinstance(dumped.get("input"), dict):
                dumped["input"] = sanitize_tool_input(dumped["input"])
            content.append(dumped)
        else:
            content.append(block)
    return content


def wire_agent_message(message: Message) -> MessageParam:
    raw = cast(
        MessageParam,
        {
            "role": message.role,
            "content": strip_excluded_fields(_serialize_agent_content(message)),
        },
    )
    return _stub_empty_content([raw])[0]


def wire_user_message(message: MessageParam) -> MessageParam:
    raw = cast(
        MessageParam,
        {
            "role": cast(Literal["user", "assistant"], message.get("role", "user")),
            "content": strip_excluded_fields(_normalize_content(message)),
        },
    )
    return _stub_empty_content([raw])[0]


def _normalize_content(message: MessageParam):
    content = message.get("content", [])
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    normalized = []
    for block in content:
        if isinstance(block, BaseModel):
            normalized.append(block.model_dump(mode="json"))
        else:
            normalized.append(block)
    return normalized


async def persist_messages(
    session_id: str,
    messages: list[MessageParam],
):
    if not messages:
        return
    await message_rows.ainsert(*(
        DBMessage(
            session_id=session_id,
            content=_normalize_content(message),
            role=message.get("role", "user"),
        )
        for message in messages
    ))
