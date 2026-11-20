Configure MCP servers in `main.py` and write an `mcp_approval_policy` that auto-approves safe calls without weakening security.

## Registering servers
`app.register_mcp_server(name, transport=..., ...)` — signature and options in `/hypergolic/harness/app/` source.
- Transports: `streamable_http`, `sse`, `stdio`.
- Auth: `none`, `token` (reads `token_env_var`), `oauth` (browser login).
- Always set `description=` (what it reaches, in task words) and `tags=`. Before activation a server lists no tools, so these are all `mcp list` and `apropos` can show.
- When a server hides `<toolset>__<tool>` tools behind one switch tool taking `{toolset: true}` flags, set `toolset_switch="<tool>"`. `mcp exec` then enables missing toolsets itself, so skills need no enable step.

## Policy
Without a policy every MCP call requires approval. Assign `app.mcp_approval_policy = fn(ctx: MCPApprovalContext) -> ToolApprovalDecision`.
- ctx carries `server`, `tool`, `input`, and `session` (branch on role to tighten or loosen).
- Return `ALLOW`, `REQUIRE_APPROVAL`, or `DENY`.
- A raising policy falls back to `REQUIRE_APPROVAL`.

Ask **"do I trust the agent to run this unattended, always?"**, not "how often do I approve this?"
- Auto-allow: read-only calls whose worst case is stale or missing data.
- Gate: anything creating/updating/deleting external state, moving data between systems, or touching billing/access/permissions.
- When in doubt, gate. Friction is cheaper than an unattended write.

Prefer one policy function with named sets of allowed tools over `if/elif` chains. Verify tool names against the server's actual list (MCP panel in the UI).

## Approach
1. Enumerate each registered server's tools (MCP panel, or ask).
2. Classify read vs write. Ask what the user trusts unattended.
3. Write the policy, assign it in `main.py`, run `validate_harness`, then `reload_harness`.
