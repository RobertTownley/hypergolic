"""`server_logs`: tail (optionally grepped) of the server's own log files."""
from unittest.mock import AsyncMock

from hypergolic.contrib.tools.server import logs
from hypergolic.contrib.tools.server.logs import ServerLogsInput, server_logs_tool
from hypergolic.harness.primitives.tool import ToolContext
from tests._factories import build_session, invoke


def _ctx() -> ToolContext:
    return ToolContext(session=build_session(), broadcast=AsyncMock(), tool_id="server_logs")


async def test_greps_before_tailing(tmp_path, monkeypatch):
    log = tmp_path / "errors.log"
    log.write_text("".join(f"{i} {'boom' if i % 2 else 'ok'}\n" for i in range(10)))
    monkeypatch.setitem(logs._PATHS, "errors", log)

    result = await invoke(server_logs_tool, ServerLogsInput(file="errors", lines=2, grep="BOOM"), _ctx())

    assert result.content[0]["text"] == "7 boom\n9 boom"


async def test_missing_file_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setitem(logs._PATHS, "server", tmp_path / "absent.log")

    result = await invoke(server_logs_tool, ServerLogsInput(), _ctx())

    assert result.is_error
