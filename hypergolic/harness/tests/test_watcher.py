from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import BaseModel, ValidationError

from hypergolic import (
    App,
    DeliveryContext,
    PollResult,
    Project,
    WatchContext,
    Watcher,
    WatchEvent,
)
from hypergolic.harness.app.lookup import after_tool_hooks_for, scoped_watchers
from hypergolic.harness.app.run import expand_paths
from hypergolic.harness.app.safe_mode import enter_safe_mode
from hypergolic.harness.app.validation import validate_app
from hypergolic.harness.extension import ExtensionContext
from hypergolic.harness.primitives.bundles import resolve_prompt
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from tests._factories import build_session


class _Params(BaseModel):
    pr: int
    repo: str = "org/repo"


class _State(BaseModel):
    cursor: int = 0


async def _poll(params: _Params, state: _State, ctx: WatchContext) -> PollResult:
    return PollResult.noop(state=state)


async def _seed(params: _Params, ctx: WatchContext) -> _State:
    return _State(cursor=params.pr)


def _make_watcher(watcher_id: str = "gh_pr", **overrides: object) -> Watcher:
    base: dict[str, object] = {
        "id": watcher_id,
        "name": "GitHub PR",
        "description": "Watches a PR",
        "params_schema": _Params,
        "state_schema": _State,
        "delivery": "wake",
        "poll": _poll,
    }
    return Watcher.model_validate({**base, **overrides})


def test_watcher_requires_delivery_and_validates_callables():
    with pytest.raises(ValidationError):
        Watcher.model_validate({
            "id": "w", "name": "W", "description": "d", "params_schema": _Params, "poll": _poll,
        })
    with pytest.raises(ValidationError, match="Invalid delivery"):
        _make_watcher(delivery="invalid")

    def sync_poll(p, s, c):
        return PollResult.noop()

    with pytest.raises(ValidationError, match="poll function must be async"):
        _make_watcher(poll=sync_poll)

    def sync_seed(p, c):
        return _State()

    with pytest.raises(ValidationError, match="seed function must be async"):
        _make_watcher(seed=sync_seed)

    with pytest.raises(ValidationError, match="interval must be positive"):
        _make_watcher(interval=timedelta(0))


def test_poll_result_builders_and_default_key():
    ev = WatchEvent(kind="review", title="New review", body="Fix x", data={"n": 1})
    assert PollResult.noop().status == "noop"
    emitted = PollResult.emit(ev, state=_State(cursor=2), next_in=timedelta(seconds=10))
    assert emitted.status == "emit" and emitted.events == [ev]
    assert emitted.next_in == timedelta(seconds=10)
    done = PollResult.complete(ev)
    assert done.status == "complete" and done.events == [ev]

    w = _make_watcher(seed=_seed)
    assert w.key(_Params(pr=42)) == '{"pr":42,"repo":"org/repo"}'
    ctx = DeliveryContext(event=ev, session=build_session(), consecutive_auto_turns=0)
    assert w.delivery_policy(ctx) == "wake"


def test_callable_delivery_policy_and_overrides():
    ev = WatchEvent(kind="review", title="t", body="b")

    def policy(ctx: DeliveryContext):
        return "stage" if ctx.consecutive_auto_turns >= 1 else "wake"

    app = App()
    app.use_defaults()
    app.register_watcher(_make_watcher(delivery=policy, prompt="Base prompt"))
    proj = Project(id="p1", name="P1", description="d", git_root="/tmp/p1")
    proj.register_watcher(_make_watcher("proj_w", delivery="stage"))
    app.register_project(proj)

    ext_ctx = ExtensionContext(repo=Path(proj.git_root), root=Path(proj.git_root), _app=app)
    assert ext_ctx.has_watcher("gh_pr")
    assert not ext_ctx.has_watcher("missing")

    app.prepend_watcher_prompt("gh_pr", prompt="First")
    app.append_watcher_prompt("gh_pr", prompt="Last")
    w = app.get_watcher("gh_pr")
    assert w is not None
    assert resolve_prompt(w, app) == "First\n\nBase prompt\n\nLast"

    app.override_watcher("gh_pr", delivery="stage", max_auto_turns=5)
    overridden = app.get_watcher("gh_pr")
    assert overridden is not None and overridden.max_auto_turns == 5
    dctx = DeliveryContext(event=ev, session=build_session(), consecutive_auto_turns=0)
    assert overridden.delivery_policy(dctx) == "stage"

    scoped = scoped_watchers(app, proj)
    assert set(scoped) == {"gh_pr", "proj_w"}
    assert scoped["gh_pr"].origin == "app"
    assert scoped["proj_w"].origin == "project:p1"

    app.remove_watcher("proj_w")
    assert app.get_watcher("proj_w") is None


def test_after_tool_validation_and_scoping(tmp_path):
    app = App()
    app.use_defaults()
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    proj = Project(id="p1", name="P1", description="d", git_root=str(repo))
    app.register_project(proj)

    def bad_hook(inp, res, ctx):
        return None

    with pytest.raises(ValueError, match="must be async"):
        app.after_tool("pull_request", cast(Any, bad_hook))

    async def h1(inp: object, res: ToolResult, ctx: ToolContext) -> None:
        return None

    async def h2(inp: object, res: ToolResult, ctx: ToolContext) -> None:
        return None

    app.after_tool("pull_request", h1)
    proj.after_tool("pull_request", h2)
    assert after_tool_hooks_for(app, proj, "pull_request") == [h1, h2]
    assert after_tool_hooks_for(app, None, "pull_request") == [h1]

    app.register_watchers([_make_watcher("dup"), _make_watcher("dup")])
    app.register_watcher(_make_watcher("bad_path", prompt_path=str(tmp_path / "missing.md")))
    expand_paths(app)
    errors = validate_app(app)
    assert any("Duplicate watcher ID: 'dup'" in e for e in errors)
    assert any("Watcher 'bad_path' prompt_path not found" in e for e in errors)

    enter_safe_mode(app)
    assert app.watchers == [] and app._after_tool_hooks == {}
