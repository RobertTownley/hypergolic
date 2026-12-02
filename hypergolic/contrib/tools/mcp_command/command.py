from hypergolic.contrib.tools.mcp_command.actions import (
    approve_mcp,
    mcp_eval_behavior,
    run_mcp,
)
from hypergolic.contrib.tools.mcp_command.parse import (
    EXEC_USAGE,
    McpInput,
    McpOutput,
    parse_mcp,
)
from hypergolic.harness.primitives.results import CommandExample
from hypergolic.harness.primitives.tool import HOST, Tool

mcp_command = Tool(
    id="mcp",
    tags=["mcp", "model-context-protocol", "external-tool", "server", "integration", "vendor"],
    name="MCP",
    description=(
        "Reach an MCP server's tools: list servers, activate one, print a tool's "
        "input schema, then call it"
    ),
    usage=(
        "mcp list | activate <server> | deactivate <server> | schema <server> <tool> | "
        f"{EXEC_USAGE.removeprefix('mcp ')}"
    ),
    guidance=(
        "`mcp list` shows servers and, once active, their tools; `mcp schema` shows a "
        "tool's arguments. Flags are the schema's field names (use dot-paths like "
        "`--meta.priority=1` for shallow nested objects); values parse as JSON unless "
        "the field is a string. Prefer `@- <<'EOF'` with YAML (no quote escaping) for "
        "deeply nested or multi-line input — JSON also works. Save large results to a "
        "file and inspect that; don't re-call. `mcp deactivate X && mcp activate X` "
        "reconnects a misbehaving server."
    ),
    input_schema=McpInput,
    output_schema=McpOutput,
    examples=[
        CommandExample(
            command="mcp list | jq -r '.[] | select(.status == \"active\") | .server'",
            note="Which servers this session is already using.",
        ),
        CommandExample(
            command="mcp activate analytics && mcp schema analytics query_chart",
        ),
        CommandExample(
            command="mcp exec analytics query_chart --chart-id=abc123 | jq '.series'",
        ),
    ],
    domain=HOST,
    approval=approve_mcp,
    eval_behavior=mcp_eval_behavior,
    parse=parse_mcp,
    run=run_mcp,
)
