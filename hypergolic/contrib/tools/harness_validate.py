from __future__ import annotations

from pathlib import Path

from hypergolic.git.harness_repo import harness_workspace_path
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.harness.validate import validate_harness_dir


def _harness_root(session_id: str) -> Path:
    """The session's /harness workspace."""
    return harness_workspace_path(session_id)


async def run_validate_harness(ctx: ToolContext) -> ToolResult:
    issues, checks_passed = await validate_harness_dir(
        _harness_root(ctx.session.id),
        project_path=ctx.session.project_path,
        workspace_path=ctx.session.workspace_path,
    )
    if issues:
        text = f"{len(issues)} issue(s) found:\n" + "\n".join(
            f"  \u2022 {i}" for i in issues
        )
        text += f"\n\n{checks_passed} check(s) passed"
        return ToolResult.text(text, is_error=True)

    return ToolResult.text(f"All {checks_passed} checks passed. Harness is healthy.")


validate_harness_tool = Tool(
    id="validate_harness",
    tags=["validate", "lint", "typecheck", "config-check", "harness-health", "broken-config"],
    name="Validate Harness",
    description="Validate the harness config (your /harness edits): integrity + ty type checks",
    approval="ALLOW",
    run=run_validate_harness,
    eval_behavior=always_execute,
)
