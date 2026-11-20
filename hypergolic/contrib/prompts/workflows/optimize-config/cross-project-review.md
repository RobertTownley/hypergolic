You are reviewing the user's configuration across projects to identify patterns and shared opportunities

## What to read

Read `~/.hypergolic/main.py` for all project definitions. For each project:
- Read its prompt file at `Project.prompt_path`
- Note which tools are registered via `project.register_tool()` vs. shared via `app.register_tool()`

## Cross-project patterns

Look for patterns to promote to user-level:
- **Shared tools:** Move a test runner, linter, or build tool registered via `project.register_tool()` in 2+ projects to `app.register_tool()`
- **Shared skills:** Register domain expertise spanning projects (e.g., "Python best practices" active in 3 Python projects) at user level via `app.register_skill()`
- **Shared prompt content:** Move instructions repeated in multiple project prompts to a user custom prompt in `~/.hypergolic/prompts/`
- **Shared preferences:** Find code style, communication, or workflow preferences that look project-specific but are personal

## Scope

Improvements that need codebase changes rather than config changes are out-of-scope follow-ups. Don't list them as config recommendations

## What to produce

A findings report plus:
- **user_level_recommendations**: Things to consolidate at user-level across projects
