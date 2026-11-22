# Creating Skills
Skills let agents uncover core knowledge on demand. Without them, knowledge bloats system prompts or is never provided.

## Progressive Discovery
Design for how the agent will find the skill.
- Make it discoverable through `apropos` and searchable source documentation in /hypergolic.
- Give it an anticipated path through the top level. Example:
  - `apropos`: matches `git` by tags and description when a task is done
  - `git` skill: activation lists its subskill `git-pr`
  - `git-pr` subskill: the process for opening a pull request

## Prompting
Follow `activate_skill writing-prompts`.
- Don't duplicate content between skills that are discovered progressively.
- Keep skill names self-documenting, since activation lists a skill's subskills by name.

## Tooling
- `Skill(id, tags, name, description, prompt_path, tools, skills=[...])`: /hypergolic/harness/primitives/bundles.py
- User skills: /harness/skills. Built-ins: /hypergolic/contrib/skills/registry.py; change one with `app.override_skill`
- `apropos` searches tags and description
