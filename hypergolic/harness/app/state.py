from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import BaseModel

    from hypergolic.harness.app.core import App

_current_app: App | None = None

#: Context-scoped override: lets a pinned harness App drive a turn
#: without touching the process-wide App every other session resolves.
_context_app: ContextVar[App | None] = ContextVar("hypergolic_context_app", default=None)


def set_app(app: App) -> None:
    global _current_app
    _current_app = app


def get_app() -> App:
    app = _context_app.get()
    if app is not None:
        return app
    if _current_app is None:
        raise RuntimeError("No App has been initialized. Call set_app() first.")
    return _current_app


def role_conclusion_schema(role_id: str | None) -> type[BaseModel]:
    from hypergolic.harness.primitives.conclusion import DEFAULT_CONCLUSION

    try:
        role = get_app().get_role(role_id) if role_id else None
    except RuntimeError:
        role = None
    if role is None or role.conclusion_schema is None:
        return DEFAULT_CONCLUSION
    return role.conclusion_schema


def live_app() -> App | None:
    """The process-wide App, ignoring any context override; None before set_app."""
    return _current_app


@contextmanager
def app_context(app: App) -> Generator[App]:
    token = _context_app.set(app)
    try:
        yield app
    finally:
        _context_app.reset(token)
