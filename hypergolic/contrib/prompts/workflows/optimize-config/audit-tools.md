Audit configured tools and sandboxes for clarity, placement, safety, and gaps

## Inspect
Read `/harness/main.py` for user tools (`app.register_tool`), project tools (`project.register_tool`), skill-gated tools, sandboxes, and built-in overrides (`override_tool`, `remove_tool`). Inspect each tool's implementation and description

## What to check
- Capability placement: harness tools are for host access, credentials, or approval gates; commands that run inside the sandbox belong in the sandbox image or `/shared` scripts, not host wrapper tools
- Scope: user-level vs. per-project vs. skill-gated
- Descriptions: state what the tool does, when to reach for it, and searchable terms for `apropos`
- Parameters, timeouts, and approval policies: auto-approve read-only operations; gate mutating or sensitive actions
- Gaps and obsolescence: repeated manual host actions or approval friction from `discovery` that warrant a parameterized tool, and tools pointing at defunct scripts or services

Report concrete findings with tools to add, modify, or remove. When nothing is worth changing, take `suppressed`
