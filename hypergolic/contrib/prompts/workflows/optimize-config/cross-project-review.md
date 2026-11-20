Review configuration across all registered projects in `/harness/main.py` to spot shared opportunities

## Inspect
Read each project's `prompt_path`, project-level tools, skills, and sandboxes in `/harness/main.py`

## What to check
- Tools, skills, or sandbox patterns duplicated across 2+ projects that should be shared at user level (`app.register_tool`, `app.register_skill`, shared modules)
- Repeated instructions across project prompts that belong in a user prompt under `/harness/prompts/`
- Personal preferences living inside a shared project prompt

Keep codebase changes outside harness config out of scope. When nothing is worth consolidating, take `suppressed`
