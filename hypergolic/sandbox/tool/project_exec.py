"""Run a command in the session's project sandbox from a harness tool.

The public entry point for custom tools (``hypergolic.run_in_project_sandbox``):
it compiles the sandbox model, starts the session's sandbox if needed, and
execs in the same containers the agent's ``cmd`` uses, rather than a second
stack keyed on the calling tool.
"""

import asyncio

from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.sandbox.model.constants import SANDBOX_TOOL_ID, WORKSPACE_MOUNT
from hypergolic.sandbox.model.sandbox import ProjectSandbox
from hypergolic.sandbox.tool.exec import run_in_sandbox
from hypergolic.sandbox.tool.project_tool import write_compose


def default_workdir(sandbox: ProjectSandbox, container: str) -> str | None:
    """``/app``, unless the container opted out of the workspace mount."""
    skipped = {c.id for c in sandbox.containers if c.skip_workspace_mount}
    return None if container in skipped else WORKSPACE_MOUNT


async def run_in_project_sandbox(
    ctx: ToolContext,
    sandbox: ProjectSandbox,
    command: str,
    *,
    container: str | None = None,
    workdir: str | None = None,
    timeout: int | None = None,
) -> ToolResult:
    """Run *command* in *container* (default: the first declared) of *sandbox*.

    *workdir* defaults to ``/app`` (none for containers that skip the
    workspace mount); *timeout* to the sandbox's ``command_timeout``.
    """
    target = container or sandbox.container_ids[0]
    if target not in sandbox.container_ids:
        return ToolResult.text(
            f"Unknown container '{target}'; sandbox '{sandbox.id}' has: "
            + ", ".join(sandbox.container_ids),
            is_error=True,
        )
    config_path = await asyncio.to_thread(write_compose, sandbox)
    return await run_in_sandbox(
        ctx,
        config_path,
        command,
        container=target,
        workdir=workdir if workdir is not None else default_workdir(sandbox, target),
        sandbox_id=SANDBOX_TOOL_ID,
        timeout=timeout if timeout is not None else sandbox.command_timeout,
    )
