from unittest.mock import patch


from hypergolic.sandbox.manager.lifecycle import stop_sandbox

from .conftest import make_sandbox_row


async def test_stop_noops(sid):
    await stop_sandbox(sid, "nonexistent")
    await make_sandbox_row(sid, status="stopped")
    with patch("hypergolic.sandbox.manager.docker._run_docker") as mock:
        await stop_sandbox(sid, "my-tool")
    mock.assert_not_called()
