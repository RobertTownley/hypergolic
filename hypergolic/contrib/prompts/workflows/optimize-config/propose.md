Synthesize the audit artifacts (`discovery`, `prompt_audit`, `tool_audit`, `skills_roles_audit`, `workflow_audit`, `cross_project_review`) into one prioritized `proposal` for user approval

- Make no config edits in this state; this is the approval gate before implementation
- Handle omitted audit artifacts cleanly (states skipped via `suppressed`)
- Group proposed changes by category (Prompts, Tools, Skills, Roles, Workflows), ordered by priority within each
- For each change, state what changes, why it matters for the user's goals, priority (`high`/`medium`/`low`), and any risk
- Separate high-impact changes from nice-to-haves honestly
