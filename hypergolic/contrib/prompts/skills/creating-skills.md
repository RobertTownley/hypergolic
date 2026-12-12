# Creating Skills

Skills load specialized knowledge, tools, and subskills on demand so base prompts stay small.

## Progressive discovery
- Write concise, task-oriented `description` and `tags` fields so `apropos` surfaces the skill when needed.
- Nest subskills (`skills=[...]`) for distinct workflows or subsystems; keep subskill names self-documenting and avoid repeating parent content.

## Authoring and customizing
- Construct skills with `Skill(id, name, description, tags=[...], prompt_path=..., tools=[...], skills=[...])` (`/hypergolic/harness/primitives/bundles.py`).
- Layer or customize shared skills on `app` or on a single `project` without forking files (scoped edits copy on write, leaving other projects untouched):
  - `append_skill_prompt(skill_id, path=... | prompt=...)` and `prepend_skill_prompt(...)`
  - `modify_skill(skill_id, add_tools=[...], remove_tools=[...], add_skills=[...], remove_skills=[...])`
  - `override_skill(skill_id, ...)` and `remove_skill(skill_id)`
