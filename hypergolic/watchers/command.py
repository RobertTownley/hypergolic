from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import Field, ValidationError

from hypergolic.commands.argv import positional
from hypergolic.db.utils import to_iso_utc
from hypergolic.harness.app.lookup import scoped_watchers
from hypergolic.harness.app.state import get_app
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import InputSchema, ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.watchers import watch_rows
from hypergolic.watchers.service import attach_watch, cancel_watch

WatchAction = Literal["list", "start", "cancel"]


class WatchCommandInput(InputSchema):
    action: WatchAction = Field(default="list")
    watcher_id: str | None = Field(default=None, description="Watcher id for start/cancel")
    key: str | None = Field(default=None, description="Optional watch key filter for cancel")
    params: str | None = Field(default=None, description="JSON object of watcher parameters for start")


async def _list_watches(ctx: ToolContext) -> ToolResult:
    app = get_app()
    project = app.find_project(ctx.session.project_id)
    available = scoped_watchers(app, project)
    active = await watch_rows.afor_session(ctx.session.id, statuses=("active",))
    lines: list[str] = []
    if active:
        lines.append("Active watches:")
        for row in active:
            err = f"  error={row.last_error}" if row.last_error else ""
            checked = f"  checked={to_iso_utc(row.last_checked_at)}" if row.last_checked_at else ""
            lines.append(
                f"  {row.watcher_id}  key={row.watch_key}  next={to_iso_utc(row.next_check_at)}{checked}{err}"
            )
    else:
        lines.append("No active watches on this session.")
    if available:
        lines.append("\nRegistered watchers:")
        for wid, w in sorted(available.items()):
            lines.append(f"  {wid} — {w.description} (every {int(w.interval.total_seconds())}s)")
    return ToolResult.text("\n".join(lines))


async def _start_watch(inp: WatchCommandInput, ctx: ToolContext) -> ToolResult:
    if not inp.watcher_id:
        return ToolResult.text("`watch start` requires a watcher_id.", is_error=True)
    raw_params: dict[str, Any] = {}
    if inp.params:
        try:
            loaded = json.loads(inp.params)
        except json.JSONDecodeError as exc:
            return ToolResult.text(f"Invalid JSON for --params: {exc}", is_error=True)
        if not isinstance(loaded, dict):
            return ToolResult.text("--params must decode to a JSON object.", is_error=True)
        raw_params = loaded
    try:
        row = await attach_watch(ctx.session, inp.watcher_id, raw_params)
    except KeyError as exc:
        return ToolResult.text(str(exc), is_error=True)
    except ValidationError as exc:
        return ToolResult.text(f"Invalid watcher params:\n{exc}", is_error=True)
    return ToolResult.text(f"Watching `{row.watcher_id}` ({row.watch_key}).")


async def _cancel_watch(inp: WatchCommandInput, ctx: ToolContext) -> ToolResult:
    count = await cancel_watch(
        ctx.session.id, watcher_id=inp.watcher_id, watch_key=inp.key,
    )
    if count == 0:
        return ToolResult.text("No matching active watches.")
    return ToolResult.text(f"Cancelled {count} watch(es).")


async def _run_watch(inp: WatchCommandInput, ctx: ToolContext) -> ToolResult:
    if inp.action == "list":
        return await _list_watches(ctx)
    if inp.action == "start":
        return await _start_watch(inp, ctx)
    return await _cancel_watch(inp, ctx)


def build_watch_command() -> Tool:
    return Tool(
        id="watch",
        name="Watch",
        tags=["watch", "poll", "events", "notifications", "background", "pr", "ci"],
        description="Inspect, start, or cancel background host watchers attached to this session",
        input_schema=WatchCommandInput,
        argv=positional("action", "watcher_id", "key", values={"params", "key"}),
        usage=(
            "watch [list]\n"
            "watch start <watcher_id> [--params '{\"pr\": 123}']\n"
            "watch cancel [watcher_id] [key] [--key K]"
        ),
        approval="ALLOW",
        eval_behavior=always_execute,
        run=_run_watch,
    )
