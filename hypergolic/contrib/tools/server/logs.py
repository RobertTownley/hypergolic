"""Tail Hypergolic's own host log files (the sandbox can't see ~/.hypergolic)."""
import asyncio
import re
from collections import deque
from typing import Literal

from hypergolic.harness.primitives import InputSchema, Tool, ToolContext, ToolResult
from hypergolic.logging import ERROR_LOG_PATH, SERVER_LOG_PATH

_PATHS = {"server": SERVER_LOG_PATH, "errors": ERROR_LOG_PATH}


class ServerLogsInput(InputSchema):
    file: Literal["server", "errors"] = "server"
    lines: int = 100
    grep: str | None = None


def _tail(inp: ServerLogsInput) -> ToolResult:
    path = _PATHS[inp.file]
    if not path.exists():
        return ToolResult.text(f"{path} does not exist yet.", is_error=True)
    pattern = re.compile(inp.grep, re.IGNORECASE) if inp.grep else None
    with path.open(errors="replace") as f:
        rows = (line for line in f if pattern.search(line)) if pattern else f
        tail = deque(rows, maxlen=inp.lines)
    return ToolResult.text("".join(tail).strip() or "(no matching lines)")


async def run_server_logs(inp: ServerLogsInput, ctx: ToolContext) -> ToolResult:
    return await asyncio.to_thread(_tail, inp)


server_logs_tool = Tool(
    id="server_logs",
    name="Server Logs",
    description=(
        "Tail Hypergolic's host log files: server.log (INFO+, incl. uvicorn) or "
        "errors.log (WARNING+). Optional case-insensitive grep applied before the tail"
    ),
    input_schema=ServerLogsInput,
    run=run_server_logs,
    approval="ALLOW",
    tags=["logs", "server", "errors", "errors.log", "crash", "traceback", "debug", "uvicorn", "tail", "diagnose"],
)
