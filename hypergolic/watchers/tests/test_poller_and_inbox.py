from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel

import hypergolic.dispatch.state as dispatch_state
from hypergolic import App, PollResult, WatchContext, Watcher, WatchEvent
from hypergolic.db.models import DBSessionEvent
from hypergolic.enums import SessionStatus
from hypergolic.harness.app.state import set_app
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.messages import message_rows
from hypergolic.sessions import session_rows
from hypergolic.sessions.operations import load_session
from hypergolic.sessions.status import (
    approval_closed,
    approval_opened,
    set_session_status,
)
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.watchers.inbox import (
    flush_pending_for_user_turn,
    maybe_drain_inbox,
    reconcile_queued_events,
    stage_queued_events,
    wake_staged_events,
)
from hypergolic.watchers.poller import poll_due_watches
from hypergolic.watchers.service import cleanup_session_watches
from hypergolic.websocket.resume import resume_interrupted_sessions
from tests.conftest import make_project, make_session


class _PrParams(BaseModel):
    pr: int


class _PrState(BaseModel):
    seen: list[int] = []


@pytest.fixture
def turn_starts():
    prev = dispatch_state._turn_runner
    started: list[tuple[str, object]] = []
    dispatch_state.register_turn_runner(lambda sid, msg: started.append((sid, msg)))
    try:
        yield started
    finally:
        dispatch_state._turn_runner = prev


async def test_attach_seed_upsert_and_wake_delivery(turn_starts):
    app = App()
    app.use_defaults()

    async def seed(p: _PrParams, ctx: WatchContext) -> _PrState:
        return _PrState(seen=[100])

    calls: list[_PrState] = []

    async def poll(p: _PrParams, st: _PrState, ctx: WatchContext) -> PollResult:
        calls.append(st)
        if 101 not in st.seen:
            ev = WatchEvent(
                kind="copilot_review",
                title=f"Copilot reviewed #{p.pr}",
                body="Fix line 12",
                data={"pr": p.pr},
            )
            return PollResult.emit(ev, state=_PrState(seen=[*st.seen, 101]))
        return PollResult.complete(
            WatchEvent(kind="merged", title=f"PR #{p.pr} merged", body="Merged"),
            state=st,
        )

    app.register_watcher(Watcher(
        id="gh_pr",
        name="GitHub PR",
        description="Watches PR",
        params_schema=_PrParams,
        state_schema=_PrState,
        key=lambda p: f"#{p.pr}",
        seed=seed,
        poll=poll,
        interval=timedelta(seconds=30),
        max_auto_turns=2,
        delivery="wake",
        prompt="Address feedback carefully.",
    ))
    set_app(app)
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(sid="s-wake", project_id="p1")
    session = load_session(sid)
    ctx = ToolContext(session=session, broadcast=AsyncMock(), tool_id="pull_request")

    key = await ctx.watch("gh_pr", {"pr": 42})
    assert key == "#42"
    rows = watch_rows.for_session(sid)
    assert len(rows) == 1 and rows[0].state == {"seen": [100]}

    watch_rows.update(rows[0].id, state={"seen": [100], "extra": True})
    await ctx.watch("gh_pr", {"pr": 42})
    assert len(watch_rows.for_session(sid)) == 1
    assert watch_rows.for_session(sid)[0].state == {"seen": [100], "extra": True}

    future_ts = datetime.now(UTC) + timedelta(minutes=2)
    polled = await poll_due_watches(future_ts)
    assert polled == 1
    assert turn_starts == [(sid, None)]
    msgs = message_rows.for_session(sid)
    assert len(msgs) == 1 and msgs[0].role == "event"
    assert session_rows.fetch_one(sid).consecutive_auto_turns == 1

    await poll_due_watches(future_ts + timedelta(minutes=2))
    assert len(turn_starts) == 2
    assert watch_rows.for_session(sid)[0].status == "completed"
    assert session_rows.fetch_one(sid).consecutive_auto_turns == 2


async def test_busy_session_queues_without_clobbering_and_caps_auto_turns(turn_starts):
    app = App()
    app.use_defaults()

    async def poll(p: _PrParams, st: None, ctx: WatchContext) -> PollResult:
        return PollResult.emit(WatchEvent(kind="review", title="R", body="B"))

    app.register_watcher(Watcher(
        id="gh_pr",
        name="GitHub PR",
        description="Watches PR",
        params_schema=_PrParams,
        poll=poll,
        interval=timedelta(seconds=10),
        max_auto_turns=1,
        delivery="wake",
    ))
    set_app(app)
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(sid="s-busy", project_id="p1")
    session = load_session(sid)
    ctx = ToolContext(session=session, broadcast=AsyncMock(), tool_id="t")
    await ctx.watch("gh_pr", {"pr": 1})

    set_session_status(sid, SessionStatus.IDLE)
    await approval_opened(sid, AsyncMock())
    t1 = datetime.now(UTC) + timedelta(minutes=1)
    await poll_due_watches(t1)
    assert turn_starts == []
    assert [e.status for e in event_rows.for_session(sid)] == ["queued"]

    await approval_closed(sid, AsyncMock())
    await maybe_drain_inbox(sid)
    assert len(turn_starts) == 1
    assert session_rows.fetch_one(sid).consecutive_auto_turns == 1

    await poll_due_watches(t1 + timedelta(minutes=1))
    assert len(turn_starts) == 1
    staged = event_rows.for_session(sid, statuses=("staged",))
    assert len(staged) == 1

    woken = await wake_staged_events(sid)
    assert woken == 1
    assert len(turn_starts) == 2
    assert session_rows.fetch_one(sid).consecutive_auto_turns == 1


async def test_poll_error_backoff_user_flush_and_cleanup(turn_starts):
    app = App()
    app.use_defaults()
    should_fail = True

    async def poll(p: _PrParams, st: None, ctx: WatchContext) -> PollResult:
        if should_fail:
            raise RuntimeError("gh rate limit")
        return PollResult.emit(WatchEvent(kind="ci", title="CI failed", body="Logs"))

    app.register_watcher(Watcher(
        id="ci",
        name="CI",
        description="CI watcher",
        params_schema=_PrParams,
        poll=poll,
        interval=timedelta(seconds=20),
        delivery="stage",
    ))
    set_app(app)
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(sid="s-err", project_id="p1")
    ctx = ToolContext(session=load_session(sid), broadcast=AsyncMock(), tool_id="t")
    await ctx.watch("ci", {"pr": 7})

    t1 = datetime.now(UTC) + timedelta(minutes=1)
    await poll_due_watches(t1)
    w = watch_rows.for_session(sid)[0]
    assert w.consecutive_errors == 1 and "gh rate limit" in (w.last_error or "")

    should_fail = False
    await poll_due_watches(t1 + timedelta(minutes=5))
    w = watch_rows.for_session(sid)[0]
    assert w.consecutive_errors == 0 and w.last_error is None
    assert len(event_rows.for_session(sid, statuses=("staged",))) == 1

    await flush_pending_for_user_turn(sid)
    assert event_rows.for_session(sid, statuses=("staged",)) == []
    assert [m.role for m in message_rows.for_session(sid)] == ["event"]

    await cleanup_session_watches(sid)
    assert watch_rows.for_session(sid, statuses=("active",)) == []


async def test_error_session_stages_wake_events_and_manual_wake_recovers(turn_starts):
    app = App()
    app.use_defaults()

    async def poll(p: _PrParams, st: None, ctx: WatchContext) -> PollResult:
        return PollResult.emit(WatchEvent(kind="review", title="Review", body="Body"))

    app.register_watcher(Watcher(
        id="gh_pr",
        name="GitHub PR",
        description="Watches PR",
        params_schema=_PrParams,
        poll=poll,
        interval=timedelta(seconds=10),
        delivery="wake",
    ))
    set_app(app)
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(sid="s-errored", project_id="p1")
    ctx = ToolContext(session=load_session(sid), broadcast=AsyncMock(), tool_id="t")
    await ctx.watch("gh_pr", {"pr": 3})

    set_session_status(sid, SessionStatus.ERROR)
    await poll_due_watches(datetime.now(UTC) + timedelta(minutes=1))
    assert turn_starts == []
    first = event_rows.for_session(sid)[0]
    assert first.status == "staged"

    event_rows.insert(DBSessionEvent(
        id="ev-queued",
        session_id=sid,
        watcher_id="gh_pr",
        watcher_name="GitHub PR",
        watch_key="#3",
        kind="ci",
        title="Queued before crash",
        body="Logs",
        status="queued",
    ))
    await stage_queued_events(sid)
    assert [e.status for e in event_rows.for_session(sid)] == ["staged", "staged"]

    woken = await wake_staged_events(sid, event_ids=[first.id])
    assert woken == 1
    assert len(turn_starts) == 1
    assert [e.id for e in event_rows.for_session(sid, statuses=("staged",))] == ["ev-queued"]

    sid_restart = make_session(sid="s-restart", project_id="p1")
    event_rows.insert(DBSessionEvent(
        id="ev-restart",
        session_id=sid_restart,
        watcher_id="gh_pr",
        watcher_name="GitHub PR",
        watch_key="#9",
        kind="merged",
        title="Merged",
        body="Done",
        status="queued",
    ))
    await reconcile_queued_events()
    assert turn_starts[-1] == (sid_restart, None)
    assert event_rows.for_session(sid_restart, statuses=("queued",)) == []

    sid_resuming = make_session(sid="s-resuming", project_id="p1")
    await session_rows.aupdate(sid_resuming, resume_pending=True)
    event_rows.insert(DBSessionEvent(
        id="ev-resuming",
        session_id=sid_resuming,
        watcher_id="gh_pr",
        watcher_name="GitHub PR",
        watch_key="#12",
        kind="review",
        title="Held until resume",
        body="Wait for WS",
        status="queued",
    ))
    before_len = len(turn_starts)
    await reconcile_queued_events()
    assert len(turn_starts) == before_len
    assert [e.status for e in event_rows.for_session(sid_resuming)] == ["queued"]

    await resume_interrupted_sessions(lambda sid_arg, msg: turn_starts.append((sid_arg, msg)))
    assert turn_starts[-1] == (sid_resuming, None)
    assert event_rows.for_session(sid_resuming, statuses=("queued",)) == []

    sid_cli = make_session(sid="s-cli", project_id="p1", origin="cli")
    cli_ctx = ToolContext(session=load_session(sid_cli), broadcast=AsyncMock(), tool_id="t")
    await cli_ctx.watch("gh_pr", {"pr": 15})
    before_cli = len(turn_starts)
    await poll_due_watches(datetime.now(UTC) + timedelta(minutes=2))
    assert len(turn_starts) == before_cli
    assert [e.status for e in event_rows.for_session(sid_cli)] == ["staged"]
