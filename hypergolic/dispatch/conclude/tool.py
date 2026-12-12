from pydantic import BaseModel

from hypergolic.commands.parsers import json_arg
from hypergolic.dispatch.state import record_conclusion
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.conclusion import (
    describe_conclusion,
    read_conclusion,
)
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext


def build_conclude_tool(schema: type[BaseModel]) -> Tool:
    async def _run(inp: BaseModel, ctx: ToolContext) -> ToolResult:
        conclusion = read_conclusion(inp)
        record_conclusion(ctx.session.id, conclusion)
        return ToolResult.text(
            f"Concluded with status `{conclusion.status}`; your turn ends after this call."
        )

    return Tool(
        id="conclude",
        name="conclude",
        description="End your turn and hand your result to your parent. Required at the end of every turn",
        tags=["finish", "wrap-up", "handoff", "outcome", "result", "done"],
        input_schema=schema,
        parse=json_arg(schema),
        usage="conclude @- <<'EOF'  (YAML or JSON object; or inline '{...}')",
        guidance=describe_conclusion(schema),
        run=_run,
        approval=always("ALLOW"),
        eval_behavior=always_execute,
    )
