# Creating Skills
Skills let agents uncover core knowledge on demand. Without them, knowledge bloats system prompts or is never provided.

## Progressive Discovery
Design for how the agent will find the skill.
- Make it discoverable through `apropos` and searchable source documentation in /hypergolic.
- Give it an anticipated path through the top level. Example:
  - System prompt: `git` is featured, so its description says to activate it when a task is done
  - `git` skill: activation lists its subskill `git-pr`
  - `git-pr` subskill: the process for opening a pull request

## Featured Skills
`featured=True` names a top-level skill, with its description, in every session's system prompt. Every session pays for it, so feature a skill only if most sessions need it and agents would otherwise miss it.
- Make its description say when to activate it ("Activate when a task is done").
- Unfeature a skill once `history` shows sessions rarely activate it.

## Prompting
Follow `activate_skill writing-prompts`.
- Don't duplicate content between skills that are discovered progressively.
- Keep skill names self-documenting, since activation lists a skill's subskills by name.

## Tooling
- `Skill(id, tags, name, description, featured, prompt_path, tools, skills=[...])`: /hypergolic/harness/primitives/bundles.py
- User skills: /harness/skills. Built-ins: /hypergolic/contrib/skills/registry.py; change one with `app.override_skill`
- `apropos` searches tags and description
