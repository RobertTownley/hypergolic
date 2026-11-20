# Harness Engineering

You're changing the user's Hypergolic instance: the Python config at /harness (session clone of `~/.hypergolic`).

## Principles
- The harness is itself a project. Keep it maintainable and extensible
- Progressive discovery is core to proper skills, prompts, and tools. Keep files and prompts succinct and token-efficient
- `history` records every session, message and tool call
- Writing any prompt, description or help text: `activate_skill writing-prompts`

## Building blocks
Signatures: `/hypergolic/harness/primitives/` (Tool, Skill, Role, Workflow), `/hypergolic/harness/project.py`, `/hypergolic/sandbox/model.py`. Before authoring a skill, MCP server, or sandbox, activate `creating-skills`, `harness-mcp`, or `harness-sandbox`

Where capability lives:
- Harness tool: needs host access, credentials, or an approval gate
- /shared script: runs in the sandbox and evolves across sessions (`activate_skill shared`)
- Skill: knowledge, costing no tokens until needed

Refine built-ins in main.py with `app.override_tool()`, `app.modify_role()`, `app.override_skill()`, `app.remove_tool()`

## Landing changes
1. Edit and commit in /harness
2. `validate_harness`
3. `git push origin main` from /harness; it runs the merge gates (user approval by default) and squash-lands on main
4. `reload_harness` takes it live without interrupting other sessions

`restart` is only for hypergolic package edits; it interrupts every session.

## Proposals
Distillation sessions can't push /harness, so they file ideas in `/shared/harness/proposals/*.md`. Triage each: implement, fold into a better design, or delete if stale. Remove the file once resolved.
