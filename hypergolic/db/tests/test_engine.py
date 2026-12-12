import asyncio
import threading

import pytest
from sqlalchemy import select
from sqlalchemy.pool import NullPool, QueuePool

from hypergolic.db.engine import (
    _async_connect_args,
    _async_url,
    _sync_connect_args,
    get_async_engine,
    run_db,
    sync_url,
)
from hypergolic.db.models import DBSession

pytestmark = pytest.mark.db


async def test_run_db_commits_writes_and_returns_results():
    def _insert(db):
        db.add(
            DBSession(
                workspace_path="/tmp/hg-test-wt", workspace_branch="main-S", base_branch="main", workspace_status="ready",
                id="s-run-db",
                model="sonnet",

                project_id="p-1",
            )
        )

    await run_db(_insert)

    role = await run_db(
        lambda db: db.execute(
            select(DBSession.role).where(DBSession.id == "s-run-db")
        ).scalar_one()
    )
    assert role == "generalist"
    assert not isinstance(get_async_engine().pool, NullPool)


@pytest.mark.parametrize(
    "configured,expected_sync,expected_async",
    [
        (
            "postgresql://u:p@h:5432/db",
            "postgresql+psycopg://u:p@h:5432/db",
            "postgresql+asyncpg://u:p@h:5432/db",
        ),
        (
            "postgresql+psycopg://u:p@h:5432/db",
            "postgresql+psycopg://u:p@h:5432/db",
            "postgresql+asyncpg://u:p@h:5432/db",
        ),
        (
            "postgresql+asyncpg://u:p@h:5432/db",
            "postgresql+psycopg://u:p@h:5432/db",
            "postgresql+asyncpg://u:p@h:5432/db",
        ),
    ],
)
def test_url_rewriting_picks_installed_drivers(
    configured, expected_sync, expected_async
):
    assert sync_url(configured) == expected_sync
    if expected_async is not None:
        assert _async_url(configured) == expected_async


@pytest.mark.parametrize(
    "url,expected_sync,expected_async",
    [
        ("postgresql://u:p@127.0.0.1:54320/db", {"sslmode": "disable"}, {"ssl": False}),
        ("postgresql://u:p@postgres:5432/db", {"sslmode": "disable"}, {"ssl": False}),
        ("postgresql://u:p@127.0.0.1:54320/db?sslmode=require", {}, {}),
        ("postgresql+asyncpg://u:p@127.0.0.1:54320/db?ssl=true", {"sslmode": "disable"}, {}),
        ("postgresql://u:p@db.example.com:5432/db", {}, {}),
    ],
)
def test_local_urls_skip_tls_negotiation_unless_requested(
    url, expected_sync, expected_async
):
    assert _sync_connect_args(url) == expected_sync
    assert _async_connect_args(url) == expected_async


def test_get_async_engine_requires_running_loop():
    with pytest.raises(RuntimeError):
        get_async_engine()


async def test_per_loop_async_engines_isolate_and_dispose_on_close():
    main_engine = get_async_engine()
    worker_engines = []

    def run_in_worker() -> None:
        async def _inner() -> None:
            eng = get_async_engine()
            worker_engines.append(eng)
            await run_db(lambda db: db.execute(select(1)).scalar_one())
            assert isinstance(eng.pool, QueuePool)
            assert eng.pool.checkedin() == 1

        asyncio.run(_inner())

    t = threading.Thread(target=run_in_worker)
    t.start()
    t.join()

    assert len(worker_engines) == 1
    assert worker_engines[0] is not main_engine
    assert get_async_engine() is main_engine
    worker_pool = worker_engines[0].pool
    assert isinstance(worker_pool, QueuePool)
    assert worker_pool.checkedin() == 0
    assert bool(getattr(main_engine.sync_engine.dispatch, "before_cursor_execute"))
    assert bool(getattr(worker_engines[0].sync_engine.dispatch, "before_cursor_execute"))
