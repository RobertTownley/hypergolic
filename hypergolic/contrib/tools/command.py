import subprocess

from pydantic import Field

from hypergolic.commands.argv import host_argv
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.results import CommandResult, InputSchema
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.tools.approval_view import (
    ApprovalView,
    BadgeBlock,
    CodeBlock,
)
from hypergolic.tools.subprocess_util import run_subprocess


class CommandInput(InputSchema):
    command: str = Field(min_length=1)
    working_directory: str | None = None
    timeout: int = Field(default=60, gt=0)


async def run_host_command(inp: CommandInput, ctx: ToolContext) -> CommandResult:
    cwd = inp.working_directory or str(ctx.session.working_directory())
    try:
        result = await run_subprocess(
            inp.command,
            shell=True,
            timeout=inp.timeout,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return CommandResult.fail(f"Command timed out after {inp.timeout} seconds.\n", exit_code=124)
    except FileNotFoundError:
        return CommandResult.fail(f"Working directory not found: {cwd}\n", exit_code=126)
    except Exception as e:
        return CommandResult.fail(f"Error executing command: {e!s}\n", exit_code=125)
    return CommandResult(stdout=result.stdout, stderr=result.stderr, exit_code=result.returncode)


command_tool = Tool(
    id="host_cmd",
    tags=["host", "unsandboxed", "outside-sandbox", "escape-hatch"],
    name="Host Command",
    description="Unsandboxed host, needs user approval",
    input_schema=CommandInput,
    argv=host_argv,
    usage="host_cmd [--cwd DIR] [--timeout SECONDS] <command...>",
    run=run_host_command,
    approval=always("REQUIRE_APPROVAL"),
    approval_view=ApprovalView(blocks=[
        CodeBlock(field="command", language="bash", max_height=104),
        BadgeBlock(field="working_directory", label="CWD", tone="info"),
    ]),
)


