from unittest.mock import AsyncMock, patch

from hypergolic.sandbox.manager.converge import converge_workspace_repos


PROVISION = "hypergolic.sandbox.manager.repo_provision.provision_sandbox"


async def test_hook_skips_non_workspace_sandboxes(sid):
    with patch(PROVISION, AsyncMock()) as provision:
        await converge_workspace_repos(sid, "my-tool")
    provision.assert_not_awaited()


async def test_hook_converges_ready_workspace_session(sid):
    with patch(PROVISION, AsyncMock()) as provision:
        await converge_workspace_repos(sid, "cmd")
    provision.assert_awaited_once()


async def test_hook_leaves_provisioning_sessions_to_creation_path():
    from tests.conftest import make_project, make_session

    make_project("p-prov")
    sid = make_session(project_id="p-prov", worktree_status="cloning")
    with patch(PROVISION, AsyncMock()) as provision:
        await converge_workspace_repos(sid, "cmd")
    provision.assert_not_awaited()
