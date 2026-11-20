Audit skills and roles for structure, discoverability, and fit. `activate_skill writing-prompts` and `writing-skill-prompts` as the rubric

## Inspect
Read `/harness/main.py` for registered skills, subskills, roles, and built-in modifications (`override_skill`, `modify_role`), along with their prompt files

## What to check
- Skill structure: parent skills should be short maps for the common case, with specialized paths split into subskills
- Descriptions: say when to activate a skill or subskill, with `apropos`-friendly search terms, without over-broad triggers
- Prompt quality: lean, condition-first, pointing at source or `/shared/knowledge` instead of restating APIs
- Role boundaries: clear scope, non-goals, and tool/skill access for each role
- Gaps and obsolescence: intermittent domain workflows from `discovery` that need a skill or role, and stale entries referencing defunct stacks or processes

Report concrete recommendations to create, modify, or remove skills and roles. When nothing is worth changing, take `suppressed`
