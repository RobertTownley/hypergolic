from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel

from hypergolic import App, PollResult, Tool, ToolResult, WatchContext, Watcher
from hypergolic.commands.broker.stream import run_command
from hypergolic.commands.registry import session_commands
from hypergolic.db.models import DBSessionEvent, DBSessionWatch
from hypergolic.harness.app.state import set_app
from hypergolic.harness.primitives.results import InputSchema
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.sessions.operations import load_session
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.watchers.command import WatchCommandInput, build_watch_command
from tests._factories import invoke
from tests.conftest import make_project, make_session


class _Params(BaseModel):
    pr: int


class _PubInput(InputSchema):
    pr: int
    fail: bool = False


async def _noop_poll(p: _Params, st: None, ctx: WatchContext) -> PollResult:
    return PollResult.noop()


def _watcher() -> Watcher:
    return Watcher(
        id="gh_pr",
        name="GitHub PR",
        description="Watches PRs",
        params_schema=_Params,
        key=lambda p: f"#{p.pr}",
        poll=_noop_poll,
        interval=timedelta(seconds=30),
        delivery="stage",
    )


async def test_after_tool_runs_on_success_and_watch_command_lifecycle():
    app = App()
    app.use_defaults()
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(sid="s-cmd", project_id="p1")
    session = load_session(sid)

    assert "watch" not in session_commands(session)

    app.register_watcher(_watcher())

    async def run_pub(inp: _PubInput, ctx: ToolContext) -> ToolResult:
        if inp.fail:
            return ToolResult.text("nope", is_error=True)
        return ToolResult.text("ok", meta={"pr_number": inp.pr})

    pub_tool = Tool(
        id="pub", name="Pub", description="Pub", input_schema=_PubInput,
        approval="ALLOW", run=run_pub,
    )
    app.register_tool(pub_tool)

    async def on_pub(inp: _PubInput, res: ToolResult, ctx: ToolContext) -> None:
        if res.meta and res.meta.get("pr_number"):
            await ctx.watch("gh_pr", {"pr": res.meta["pr_number"]})

    app.after_tool("pub", on_pub)
    set_app(app)

    assert "watch" in session_commands(session)
    ctx = ToolContext(session=session, broadcast=AsyncMock(), tool_id="pub")

    failed = await run_command(pub_tool, _PubInput(pr=5, fail=True), ctx)
    assert failed.is_error
    assert watch_rows.for_session(sid) == []

    ok = await run_command(pub_tool, _PubInput(pr=5), ctx)
    assert not ok.is_error
    assert [r.watch_key for r in watch_rows.for_session(sid, statuses=("active",))] == ["#5"]

    watch_cmd = build_watch_command()
    listed = await invoke(watch_cmd, WatchCommandInput(action="list"), ctx)
    assert "gh_pr  key=#5" in listed.first_text()

    started = await invoke(
        watch_cmd, WatchCommandInput(action="start", watcher_id="gh_pr", params='{"pr": 9}'), ctx,
    )
    assert not started.is_error
    assert len(watch_rows.for_session(sid, statuses=("active",))) == 2

    cancelled = await invoke(
        watch_cmd, WatchCommandInput(action="cancel", watcher_id="gh_pr", key="#5"), ctx,
    )
    assert "Cancelled 1" in cancelled.first_text()
    assert [r.watch_key for r in watch_rows.for_session(sid, statuses=("active",))] == ["#9"]


@pytest.mark.db
def test_session_watch_and_event_routes(api_client):
    app = App()
    app.use_defaults()
    app.register_watcher(_watcher())
    set_app(app)
    make_project("p1", "P1", "/tmp/p1")
    sid = make_session(sid="s-api", project_id="p1")

    watch_rows.insert(DBSessionWatch(
        id="w-api",
        session_id=sid,
        watcher_id="gh_pr",
        watch_key="#11",
        params={"pr": 11},
        status="active",
    ))
    event_rows.insert(DBSessionEvent(
        id="ev-api",
        session_id=sid,
        watch_id="w-api",
        watcher_id="gh_pr",
        watcher_name="GitHub PR",
        watch_key="#11",
        kind="review",
        title="Copilot reviewed #11",
        body="Comment",
        status="staged",
    ))

    sessions = {s["id"]: s for s in api_client.get("/api/sessions").json()}
    assert sessions[sid]["active_watch_count"] == 1
    assert sessions[sid]["staged_event_count"] == 1

    state = api_client.get(f"/api/sessions/{sid}/watches").json()
    assert len(state["watches"]) == 1 and state["watches"][0]["watcher_name"] == "GitHub PR"
    assert len(state["events"]) == 1 and state["events"][0]["title"] == "Copilot reviewed #11"

    dismiss_resp = api_client.post(f"/api/sessions/{sid}/events/dismiss", json={"event_ids": ["ev-api"]})
    assert dismiss_resp.status_code == 200 and dismiss_resp.json()["count"] == 1

    del_resp = api_client.delete(f"/api/sessions/{sid}/watches/w-api")
    assert del_resp.status_code == 200
    after = api_client.get(f"/api/sessions/{sid}/watches").json()
    assert after == {"watches": [], "events": []}
