Configure MCP servers on `app` or a `Project` and define an `mcp_approval_policy` that auto-approves safe read calls without weakening security.

## Registering servers
Call `app.register_mcp_server(name, transport=..., ...)` for global servers or `project.register_mcp_server(name, transport=..., ...)` for project-scoped servers (`app` definitions take precedence on ID collisions).
- Transports: `streamable_http`, `sse`.
- Auth: `none`, `token` (reads `token_env_var`), `oauth` (browser login).
- Always set `description=` and `tags=` so `mcp list` and `apropos` can discover the server before activation.
- Set `toolset_switch="<tool>"` when a server gates `<toolset>__<tool>` tools behind an enable tool.

## Approval policy
Without a policy, every MCP call requires approval. Set `app.mcp_approval_policy` and optionally `project.mcp_approval_policy` (`Callable[[MCPApprovalContext], ToolApprovalDecision]`):
- `ctx` provides `server`, `tool`, `input`, and `session`.
- Return `ALLOW`, `REQUIRE_APPROVAL`, or `DENY` (exceptions fall back to `REQUIRE_APPROVAL`).
- Policy precedence:
  - On global (`app`) servers, `app.mcp_approval_policy` governs and a project policy can only tighten decisions, never loosen them.
  - On project-only servers, `app.mcp_approval_policy` `DENY` always blocks, `ALLOW` permits unless the project policy denies, and `REQUIRE_APPROVAL` defers to `project.mcp_approval_policy`.
- Auto-allow only deterministic read-only operations; gate writes, state transitions, and permission changes.
