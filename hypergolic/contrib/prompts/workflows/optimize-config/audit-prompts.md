You are auditing all prompt layers for quality, placement, and completeness

## Prompt layers to evaluate

Read each prompt file in assembly order:
1. **Role prompt** — the active role's prompt (built-in defaults ship in the installed `hypergolic` package; user overrides in `~/.hypergolic/prompts/`)
2. **User custom prompts** — `~/.hypergolic/prompts/`
3. **Project prompt** — the path in `Project.prompt_path` in `~/.hypergolic/main.py`
4. **Skill prompts** — any active skills' prompts

Read `~/.hypergolic/main.py` to find prompt paths for each project and skill

## What to check

**Redundancy:** Is the same information repeated across layers? Content should live at exactly one level

**Misplacement:**
- Personal code style preferences, or generic instructions that apply to all projects, in the project prompt (should be user custom prompts in `~/.hypergolic/prompts/`)
- Project-specific information in the user system prompt
- Project architecture in a user custom prompt when the team should see it (should be project prompt)

**Gaps:**
- Does the project prompt explain architecture, tech stack, and key conventions?
- Does it say how to run tests, build, and lint?
- Does it cover domain concepts the agent needs?
- Are team conventions documented (PR format, commit style, naming)?

**Verbosity:** Every prompt token is consumed in every message. Remove instructions the agent would follow anyway. Move rare ones into a skill

**Quality:** Are instructions clear and actionable? Do they explain *why*, not just *what*? Do layers contradict each other?

## What to produce

A findings report with specific, actionable recommendations. For each issue:
- **location**: Which prompt file
- **issue**: What's wrong
- **recommendation**: What to change
- **priority**: high (actively hurting), medium (room for improvement), low (nice to have)
