from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from hypergolic.db.models import DBSession, DBSessionEvent, DBSessionWatch
from hypergolic.messages.content_blocks import serialize_content_blocks
from hypergolic.sessions import session_rows
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.watchers.formatting import build_event_message, format_event_envelope


def test_format_event_envelope_and_message_serialization():
    text = format_event_envelope(
        watcher_id="gh_pr",
        watch_key="#482",
        kind="review",
        title='Copilot reviewed "PR" #482',
        body="Inline comment on foo.py",
        prompt="Address valid feedback.",
    )
    assert 'watcher="gh_pr"' in text
    assert 'title="Copilot reviewed &quot;PR&quot; #482"' in text
    assert "<instructions>\nAddress valid feedback.\n</instructions>" in text
    assert "Inline comment on foo.py\n</event>" in text

    ev = DBSessionEvent(
        session_id="s-1",
        watcher_id="gh_pr",
        watcher_name="GitHub PR",
        watch_key="#482",
        kind="review",
        title="Copilot reviewed #482",
        body="Inline comment",
        data={"comments": 2},
        prompt="Fix it.",
        status="queued",
    )
    msg = build_event_message(ev)
    assert msg.role == "event"
    serialized = serialize_content_blocks(msg.content)
    assert serialized[0]["meta"] == {
        "watcher_id": "gh_pr",
        "watcher_name": "GitHub PR",
        "watch_key": "#482",
        "kind": "review",
        "title": "Copilot reviewed #482",
        "body": "Inline comment",
        "data": {"comments": 2},
    }


@pytest.mark.db
async def test_watch_and_event_rows_postgres():
    now = datetime.now(UTC)
    session_rows.insert(
        DBSession(
            id="s-watch",
            model="claude-sonnet-4-6",
            role="generalist",
            project_id="p-1",
            workspace_path="/tmp/ws",
            base_branch="main",
        )
    )
    w = DBSessionWatch(
        id="w-1",
        session_id="s-watch",
        watcher_id="gh_pr",
        watch_key="#10",
        params={"pr": 10},
        state={"seen": [1]},
        status="active",
        next_check_at=now - timedelta(seconds=5),
    )
    await watch_rows.ainsert(w)
    assert (await watch_rows.aget_target("s-watch", "gh_pr", "#10")) is not None
    due = await watch_rows.adue(now)
    assert [r.id for r in due] == ["w-1"]

    await watch_rows.aupdate("w-1", state={"seen": [1, 2]}, consecutive_errors=1, last_error="boom")
    updated = await watch_rows.afetch("w-1")
    assert updated is not None and updated.state == {"seen": [1, 2]} and updated.last_error == "boom"

    ev = DBSessionEvent(
        id="ev-1",
        session_id="s-watch",
        watch_id="w-1",
        watcher_id="gh_pr",
        watcher_name="GitHub PR",
        watch_key="#10",
        kind="review",
        title="New review",
        body="Body",
        status="queued",
    )
    await event_rows.ainsert(ev)
    assert await event_rows.aqueued_session_ids() == ["s-watch"]
    changed = await event_rows.aupdate_status("s-watch", to_status="staged", from_statuses=("queued",))
    assert changed == 1
    assert await event_rows.aqueued_session_ids() == []
    staged = await event_rows.afor_session("s-watch", statuses=("staged",))
    assert [r.id for r in staged] == ["ev-1"]

    changed = await event_rows.aupdate_status("s-watch", to_status="dismissed", from_statuses=("staged",))
    assert changed == 1

    cancelled = await watch_rows.acancel_matching("s-watch", watcher_id="gh_pr")
    assert cancelled == 1
