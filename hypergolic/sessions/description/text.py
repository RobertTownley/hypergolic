from typing import Any

from hypergolic.messages import message_rows
from hypergolic.messages.content_blocks import extract_text

PREVIEW_MAX_CHARS = 2000


def _user_contents(session_id: str) -> list[list[Any]]:
    return [
        r.content for r in message_rows.for_session(session_id)
        if r.role == "user" and not r.truncated
    ]


def count_user_text_chars(session_id: str) -> int:
    return sum(len(extract_text(c)) for c in _user_contents(session_id))


def get_user_text_preview(session_id: str) -> str:
    parts = [extract_text(c) for c in _user_contents(session_id)]
    return "\n".join(p for p in parts if p)[:PREVIEW_MAX_CHARS]
