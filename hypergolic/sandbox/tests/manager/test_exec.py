
import pytest

from hypergolic.sandbox.manager.exec import exec_in_sandbox
from hypergolic.sandbox.manager.types import SandboxError

from .conftest import make_sandbox_row


@pytest.mark.parametrize("status, compose_project, match", [
    (None, None, "starting up"),
    ("error", "hg-x", "error state"),
    ("pending", "hg-x", "starting up"),
    ("stopped", "hg-x", "'stopped' state"),
    ("running", None, "no compose project"),
])
async def test_guard_errors(sid, status, compose_project, match):
    if status is not None:
        await make_sandbox_row(sid, status=status, config_path="/fake", compose_project=compose_project)
    with pytest.raises(SandboxError, match=match):
        await exec_in_sandbox(sid, "my-tool", "ls")
