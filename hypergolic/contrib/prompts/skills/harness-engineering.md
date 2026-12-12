# Harness Engineering

You edit the user's Hypergolic instance at `/harness` (session clone of `~/.hypergolic`).

## Principles
- Treat the harness as production software: modular, typed, and easy to extend across org, team, and personal layers.
- Use progressive discovery so prompts stay lean and skills load knowledge only when needed.
- Inspect past sessions, messages, and tool calls with `history`.
- Activate `writing-prompts` before authoring prompts, descriptions, or help text.

## Building blocks
Signatures live in `/hypergolic/harness/primitives/`, `/hypergolic/harness/project.py`, `/hypergolic/harness/extension.py`, and `/hypergolic/sandbox/model/`. Before authoring skills, MCP servers, sandboxes, or extensions, activate `creating-skills`, `harness-mcp`, `harness-sandbox`, or `harness-extensions`.

Choose the right layer:
- Use a plugin (`app.use`) for org-wide models, MCP servers, policies, and reusable tool or skill exports
- Use an extension (`app.extend`) for repo-committed `Project` config shared by a team
- Use `/harness` to layer personal prompts, overrides, watchers, and experimental tools onto `app` or a `Project` (`append_prompt`, `append_skill_prompt`, `modify_skill`, `override_tool`, `override_skill`, `register_watcher`, `after_tool`, `override_watcher`, `modify_role`, `modify_sandbox`)

## Landing changes
1. Edit and commit in `/harness`.
2. Run `validate_harness`.
3. Run `git push origin main` from `/harness` to run merge gates and squash-land on `main`.
4. Run `reload_harness` to apply changes without interrupting running sessions (`restart` is only for Hypergolic package changes).
