from __future__ import annotations

from html import escape
from typing import Any, cast

from anthropic.types.tool_result_block_param import Content

from hypergolic.db.models import DBMessage, DBSessionEvent
from hypergolic.ids import new_id


def format_event_envelope(
    *,
    watcher_id: str,
    watch_key: str,
    kind: str,
    title: str,
    body: str,
    prompt: str | None = None,
) -> str:
    attrs = (
        f'watcher="{escape(watcher_id, quote=True)}" '
        f'kind="{escape(kind, quote=True)}" '
        f'key="{escape(watch_key, quote=True)}" '
        f'title="{escape(title, quote=True)}"'
    )
    parts: list[str] = []
    if prompt and prompt.strip():
        parts.append(f"<instructions>\n{prompt.strip()}\n</instructions>")
    if body.strip():
        parts.append(body.strip())
    inner = "\n\n".join(parts)
    return f"<event {attrs}>\n{inner}\n</event>" if inner else f"<event {attrs} />"


def build_event_message(row: DBSessionEvent) -> DBMessage:
    text = format_event_envelope(
        watcher_id=row.watcher_id,
        watch_key=row.watch_key,
        kind=row.kind,
        title=row.title,
        body=row.body,
        prompt=row.prompt,
    )
    meta: dict[str, Any] = {
        "watcher_id": row.watcher_id,
        "watcher_name": row.watcher_name,
        "watch_key": row.watch_key,
        "kind": row.kind,
        "title": row.title,
        "body": row.body,
    }
    if row.data is not None:
        meta["data"] = row.data
    block = cast(Content, {"type": "text", "text": text, "meta": meta})
    return DBMessage(
        id=new_id(),
        session_id=row.session_id,
        role="event",
        content=[block],
    )
