import asyncio
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any, cast
from weakref import WeakKeyDictionary

import sqlalchemy
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from sqlalchemy import Engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext import asyncio as sa_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import Session

from hypergolic.config.settings import settings

_engine: Engine | None = None
_async_engines: WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[str, AsyncEngine]
] = WeakKeyDictionary()
_engine_lock = threading.Lock()
_async_engine_lock = threading.Lock()

_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "postgres"})


def _async_url(url: str) -> str:
    """Map a sync SQLAlchemy URL to its asyncpg counterpart.

    Postgres URLs written for the sync driver (``postgresql://`` /
    ``postgresql+psycopg://``) are rewritten to ``postgresql+asyncpg://``
    so the runtime awaits real nonblocking I/O while Alembic and other sync
    consumers keep the original psycopg URL.
    """
    scheme, sep, rest = url.partition("://")
    dialect = scheme.split("+", 1)[0]
    return f"{dialect}+asyncpg{sep}{rest}"


_ASYNC_DRIVERS = frozenset({"asyncpg", "psycopg_async"})


def sync_url(url: str) -> str:
    """Pin sync URLs to an explicit installed driver.

    A bare ``postgresql://`` URL resolves to psycopg2, which is not
    installed; psycopg (v3) is. An explicitly async URL (what someone
    configuring an async app is likely to write) has no sync DBAPI at all.
    Either way, rewrite the scheme so Alembic and every synchronous consumer
    bind to the driver actually present.
    """
    scheme, sep, rest = url.partition("://")
    dialect, _, driver = scheme.partition("+")
    if driver and driver not in _ASYNC_DRIVERS:
        return url
    return f"{dialect}+psycopg{sep}{rest}"


def _sync_connect_args(url: str) -> dict[str, object]:
    parsed = make_url(url)
    if parsed.host in _LOCAL_HOSTS and "sslmode" not in parsed.query:
        return {"sslmode": "disable"}
    return {}


def _async_connect_args(url: str) -> dict[str, object]:
    parsed = make_url(url)
    if (
        parsed.host in _LOCAL_HOSTS
        and "ssl" not in parsed.query
        and "sslmode" not in parsed.query
    ):
        return {"ssl": False}
    return {}


_instrument_lock = threading.Lock()


def _ensure_instrumented() -> None:
    instrumentor = SQLAlchemyInstrumentor()
    if not instrumentor.is_instrumented_by_opentelemetry:
        with _instrument_lock:
            if not instrumentor.is_instrumented_by_opentelemetry:
                instrumentor.instrument(skip_dep_check=True)


def _create_engine() -> Engine:
    _ensure_instrumented()
    url = sync_url(settings.HYPERGOLIC_DATABASE_URL)
    return sqlalchemy.create_engine(url, connect_args=_sync_connect_args(url))


def _create_async_engine(url: str) -> AsyncEngine:
    _ensure_instrumented()
    return sa_asyncio.create_async_engine(url, connect_args=_async_connect_args(url))


def _dispose_on_loop_close(loop: asyncio.AbstractEventLoop) -> None:
    orig_close = loop.close

    def _closing() -> None:
        with _async_engine_lock:
            per_url = _async_engines.pop(loop, None)
        if per_url and not loop.is_closed() and not loop.is_running():
            for engine in per_url.values():
                try:
                    loop.run_until_complete(engine.dispose())
                except Exception:
                    engine.sync_engine.dispose(close=False)
        orig_close()

    cast(Any, loop).close = _closing


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = _create_engine()
    return _engine


def get_async_engine() -> AsyncEngine:
    loop = asyncio.get_running_loop()
    url = _async_url(settings.HYPERGOLIC_DATABASE_URL)
    per_url = _async_engines.get(loop)
    if per_url is not None and (engine := per_url.get(url)) is not None:
        return engine
    with _async_engine_lock:
        per_url = _async_engines.get(loop)
        if per_url is None:
            per_url = {}
            _async_engines[loop] = per_url
            _dispose_on_loop_close(loop)
        engine = per_url.get(url)
        if engine is None:
            engine = _create_async_engine(url)
            per_url[url] = engine
    return engine


@contextmanager
def get_db() -> Generator[Session]:
    with Session(get_engine(), expire_on_commit=False) as session, session.begin():
        yield session


def _run_sync_in_session[T](session: Session, fn: Callable[[Session], T]) -> T:
    with session.begin():
        return fn(session)


async def run_db[T](fn: Callable[[Session], T]) -> T:
    """Run *fn* against a DB session, off the event loop.

    *fn* is written against the synchronous ``Session`` API — query
    execution *and* attribute loads on returned rows must all happen inside
    it, since the session is committed and closed before the result returns
    (``expire_on_commit=False`` keeps already-loaded attributes usable).

    ``run_sync`` drives the sync-style *fn* inside a greenlet; when the ORM
    performs I/O it awaits asyncpg on the event loop itself — no thread hop,
    and concurrency is bounded by the connection pool rather than the thread
    pool.
    """
    async with AsyncSession(get_async_engine(), expire_on_commit=False) as session:
        return await session.run_sync(_run_sync_in_session, fn)
