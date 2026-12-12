Create or edit a project extension (`app.extend`) or shared plugin (`app.use`). Reference: "Project Extensions and Plugins" in `/hypergolic/docs/advanced-usage.md`.

## Choosing a scope
- Use a plugin (`app.use`) for org-wide or cross-project config (`Plugin(setup=fn, options=...)`); `setup` receives `ctx.app`, `ctx.root`, `ctx.repo`, and `ctx.options`
- Use an extension (`app.extend`) for single-repo team config (`Extension(project=build, options=...)`); `build` receives `ctx.repo`, `ctx.root`, `ctx.options`, `ctx.resolved_sha`, and read-only `ctx.has_tool` / `ctx.has_skill` / `ctx.has_watcher` / `ctx.has_mcp_server`, and returns one `Project`
- Use `/harness/main.py` to layer personal rules, tools, watchers, and sandbox tweaks onto the returned `Project` without forking team files:
  - `project.append_prompt(path=...)` / `project.prepend_prompt(path=...)`
  - `project.append_skill_prompt(skill_id, path=...)` / `project.modify_skill(skill_id, add_tools=[...])`
  - `project.override_tool(tool_id, ...)` / `project.override_skill(skill_id, ...)` / `project.override_watcher(watcher_id, ...)`
  - `project.register_watcher(...)` / `project.after_tool(tool_id, hook)`
  - `project.modify_sandbox(lambda sb: sb.allow_egress(...))`

## Writing an extension
- Define `extension = Extension(project=build, options=...)` in `extension.py` (for example under `.agents/harness/`).
- Set `git_root=str(ctx.repo)` and read prompt/skill files from `ctx.root`.
- Use relative imports (`from .tools import ...`), and include an empty `__init__.py` so static type checkers resolve relative imports.
- Declare host package requirements in `pyproject.toml` under `[dependency-groups].dev` or `[tool.hypergolic].dependencies` when you want to keep `[project].dependencies` empty for repository security scanners.
- Mark machine-specific host mounts with `HostMount(..., optional=True)` so teammates without that directory can start the sandbox cleanly.
- Register project-specific MCP servers with `project.register_mcp_server(...)` and `project.mcp_approval_policy`.

## Validating and landing
- Edit the extension in `/app`, not `/harness`, and run `validate_harness` to validate and type-check both `/harness` and your workspace extension edits.
- Land extension changes through `/app`. Once merged to the target `ref` (default `"main"`, falling back to `"origin/main"`), run `reload_harness`.
- Pass `on_error="warn"` to `app.extend(...)` if you want missing dependencies or refs to degrade gracefully into validation errors instead of aborting `main.py` import.
