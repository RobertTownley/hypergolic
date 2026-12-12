from typing import Literal

from hypergolic.harness.primitives.results import InputSchema
from hypergolic.json_types import JsonObject

Subcommand = Literal["sql", "sessions", "messages", "calls", "invocation", "search", "compare", "schema"]
SUBCOMMANDS: tuple[str, ...] = Subcommand.__args__
BLOCK_TYPES = ("text", "tool_use", "tool_result", "thinking")
COUNT_KEYS = {"tool": "tool_name", "status": "status", "session": "session_id", "exit": "exit_code"}


class HistoryInput(InputSchema):
    command: Subcommand = "sql"
    query: str = ""
    as_json: bool = False
    since: str | None = None
    limit: int = 20
    project: str | None = None
    parent: str | None = None
    roots: bool = False
    role: str | None = None
    model: str | None = None
    status: str | None = None
    match: str | None = None
    session: str | None = None
    tool: str | None = None
    seq: str | None = None
    blocks: str = "text,tool_use,tool_result"
    count_by: str | None = None
    regex: bool = False
    exact: bool = False
    by_session: bool = False
    half_life: str | None = None
    context: int = 120
    max_chars: int | None = None


class HistoryOutput(InputSchema):
    columns: list[str] = []
    rows: list[JsonObject] = []
    rowcount: int | None = None
    total: int | None = None
    note: str | None = None
