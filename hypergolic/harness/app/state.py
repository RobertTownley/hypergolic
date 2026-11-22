from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Generator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App
    from hypergolic.output.format import OutputFormat

_current_app: App | None = None

#: Context-scoped override: lets a pinned harness App drive a turn
#: without touching the process-wide App every other session resolves.
_context_app: ContextVar["App | None"] = ContextVar("hypergolic_context_app", default=None)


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


def role_output_format(
    role_id: str | None, *, is_child: bool = False
) -> OutputFormat | None:
    if role_id is None:
        return None
    try:
        role = get_app().get_role(role_id)
    except RuntimeError:
        return None
    if role is None:
        return None
    if role.output_format is not None:
        return role.output_format
    if is_child:
        from hypergolic.output import CHAT_OUTPUT

        return CHAT_OUTPUT
    return None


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
