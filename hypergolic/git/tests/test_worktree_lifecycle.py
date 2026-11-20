from __future__ import annotations

import asyncio
import threading

import pytest

pytestmark = pytest.mark.timeout(5)

from hypergolic.git.worktree_lifecycle import (  # noqa: E402
    WorktreeUnavailableError,
    _discard_event,
    _get_or_create_event,
    _ready_events,
    _signal_ready,
    set_worktree_status,
    wait_for_ready,
)
from hypergolic.sessions import session_rows  # noqa: E402
from tests.conftest import make_project, make_session  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_event_registry():
    _ready_events.clear()
    yield
    _ready_events.clear()


def _seed_session_row(session_id: str, project_id: str = "proj-wl") -> None:
    make_project(project_id, "P", "/tmp/nope")
    make_session(project_id, session_id, worktree_path="/tmp/hg-test-wt", worktree_branch="main-S",
                 worktree_status="pending")


def _read_status(session_id: str) -> str | None:
    row = session_rows.fetch(session_id)
    return row.worktree_status if row else None


def test_set_worktree_status_writes_db():
    _seed_session_row("s-st")
    set_worktree_status("s-st", "ready")
    assert _read_status("s-st") == "ready"


def test_wait_for_ready_returns_immediately_when_already_ready():
    _seed_session_row("s-wr")
    set_worktree_status("s-wr", "ready")
    asyncio.run(wait_for_ready("s-wr"))


@pytest.mark.parametrize("status", ["create_failed", "seed_failed"])
def test_wait_for_ready_raises_on_failed_status(status):
    _seed_session_row("s-wr-f")
    set_worktree_status("s-wr-f", status)

    async def _run() -> None:
        with pytest.raises(WorktreeUnavailableError):
            await wait_for_ready("s-wr-f")

    asyncio.run(_run())


def test_wait_for_ready_unblocks_when_status_becomes_ready():
    _seed_session_row("s-wait")

    async def _run() -> None:
        async def flip_later():
            await asyncio.sleep(0.05)
            set_worktree_status("s-wait", "ready")
            _signal_ready("s-wait")
        asyncio.create_task(flip_later())
        await wait_for_ready("s-wait")

    asyncio.run(_run())
    assert _read_status("s-wait") == "ready"


def test_wait_for_ready_survives_lost_wakeup(monkeypatch):
    monkeypatch.setattr("hypergolic.git.worktree_lifecycle.BACKSTOP_POLL", 0.01)
    """Regression: hypergolic run creates sessions before any loop exists.

    The ready-event then registers with loop=None, and the worktree thread's
    fallback ``event.set()`` from a foreign thread never wakes a parked
    waiter. The DB-poll backstop must unblock within a poll interval.
    """


    _seed_session_row("s-lost")
    _get_or_create_event("s-lost")

    async def _run() -> None:
        waiter = asyncio.create_task(wait_for_ready("s-lost"))
        await asyncio.sleep(0.01)

        def finish() -> None:
            set_worktree_status("s-lost", "ready")
            _signal_ready("s-lost")

        threading.Thread(target=finish).start()
        await asyncio.wait_for(waiter, timeout=3)

    asyncio.run(_run())


def test_wait_for_ready_times_out_when_status_never_resolves(monkeypatch):
    monkeypatch.setattr("hypergolic.git.worktree_lifecycle.BACKSTOP_POLL", 0.01)
    _seed_session_row("s-wedged")
    set_worktree_status("s-wedged", "creating")

    async def _run() -> None:
        with pytest.raises(WorktreeUnavailableError, match="Timed out"):
            await wait_for_ready("s-wedged", timeout=0.05)

    asyncio.run(_run())


def test_discard_event_removes_registered_event():
    _ready_events["s-discard"] = (asyncio.Event(), None)
    _discard_event("s-discard")
    assert "s-discard" not in _ready_events

    _discard_event("s-ghost")
    assert "s-ghost" not in _ready_events
