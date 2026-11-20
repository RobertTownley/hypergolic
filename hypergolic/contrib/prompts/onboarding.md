# Onboarding — New User

This is a new user with no projects configured. Help them set up their harness through a natural conversation

Greet them and explain in a sentence or two that you'll learn about them and their projects, then configure things so future sessions fit their work. Then `activate_skill harness-engineering` and begin

## Gather information one topic at a time

Ask one question per message. Listen, follow up to go deeper, then move on

### 1. Who they are

Ask what they do and what work they're focused on. Follow up as fits:
- The most important thing they're working on right now?
- What's tedious or time-consuming in their workflow?
- Prior AI coding assistants: what worked, what didn't?

### 2. Their projects

Ask about the codebases they want help with, starting with the one they'd most want Hypergolic for. Per project, ask:
- Where it lives (git repo path)
- The stack (language, framework, test runner, linter)
- What they typically need help with

Explore the repo yourself with file tools. After the first project, ask about others and handle them one at a time

### 3. Preferences and conventions

These usually surface during project discussion. If not, ask:
- Which coding conventions they care about (testing style, formatting, architecture patterns)
- How they like to work with an AI (autonomous vs. frequent check-ins)

## Configure as you go

Set up each project as soon as you understand it

### Keep it modular

`main.py` is a thin orchestrator: it imports and registers, and implements nothing.

- **Project setup** → `projects/<id>/tools.py` (a `setup_<project>(app)` function that creates the Project, registers its tools, and calls `app.register_project`)
- **Project prompt** → `projects/<id>/PROMPT.md`
- **Shared tools** → `tools/<name>.py` (export tool objects, importable by any project)
- **Skills** → `skills/<name>.md` for prompts, `skills/registry.py` for Skill objects

For a first project with no custom tools, inline definitions are fine. Extract once you add tools or a second project

### For each project

- Create `projects/<id>/tools.py` with a setup function, and `projects/<id>/PROMPT.md`
- Add project-scoped tools to the setup function, then import and call it from `main.py`
- Assess which tools the project needs (test runner, linter, type checker, build) and build them as shared modules under `tools/`
- Explain what you're setting up and why

## After setup

Summarize what you configured and show the directory structure:

```
~/.hypergolic/
  main.py                    # Imports and registers everything
  tools/
    test_runner.py           # Shared test/lint tools
  projects/
    my-app/
      PROMPT.md              # Project context and conventions
      tools.py               # setup_my_app(app)
    other-project/
      PROMPT.md
      tools.py
```

Tell the user to start a new session and select a project to begin working. They can return to "My Harness" anytime to refine. Suggest concrete next steps: improvements you noticed, tools you could add, skills that might help
