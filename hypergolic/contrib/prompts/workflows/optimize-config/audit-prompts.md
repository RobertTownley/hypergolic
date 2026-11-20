Audit all prompt layers for token efficiency, placement, accuracy, and gaps. `activate_skill writing-prompts` and evaluate every prompt against its rules

## Inspect
Read `/harness/main.py` to locate and review:
- Role prompts (built-ins in `/hypergolic/contrib/prompts/roles/`, overrides in `/harness`)
- User prompts in `/harness/prompts/`
- Project prompt at `Project.prompt_path`
- Active skill prompts

## What to check
- Redundancy and contradictions across layers; each rule belongs at one level
- Misplacement: personal preferences in project prompts, or project-specific facts in always-on user prompts
- Always-on bloat: filler, persona boilerplate, one-off incidents, or situational instructions that belong in a skill, `--help`, or `/shared/knowledge`
- Gaps: missing stack info, check commands, non-obvious conventions, or off-limits paths
- Drift: instructions referencing removed tools, paths, or conventions

Report concrete findings with file location, issue, recommendation, and priority (`high`, `medium`, `low`). When nothing is worth changing, take `suppressed`
