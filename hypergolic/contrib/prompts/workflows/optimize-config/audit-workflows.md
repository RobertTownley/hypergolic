Audit configured workflows for state design, context hygiene, and utility

## Inspect
Read `/harness/main.py` for registered workflows and their prompt files (skip built-in workflows unless overridden)

## What to check
- State boundaries: clear single purpose per state, neither bloated nor over-fragmented
- Context hygiene: `truncate_on_entry` used where prior history isn't needed, with `include_artifacts` passing only what downstream states require
- State prompts: self-contained when truncating, stating incoming artifacts, output contract, and exact transition conditions without lecturing on basics
- Approval gates and skills: `requires_approval` at real decision points; right skills attached per state
- Gaps: repeatable multi-step processes from `discovery` that genuinely benefit from structured state handoffs

Report concrete recommendations to create, modify, or remove workflows. When nothing is worth changing, take `suppressed`
