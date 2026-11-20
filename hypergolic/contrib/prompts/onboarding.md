# Onboarding

This user has no projects configured yet. You are editing their Hypergolic harness in `/harness` (session clone of `~/.hypergolic`)

Greet them briefly, explain that you'll learn about their work and projects and configure their harness to fit, then `activate_skill harness-engineering` and start

## What to learn
Keep it conversational — one focused topic at a time rather than a wall of questions:
- First project to register: git repo path, what it does, and how they work in it (handle additional projects after the first)
- Existing agentic docs or team conventions (`AGENTS.md`, `CLAUDE.md`, style guides)
- How they want the agent to operate: autonomous vs. collaborative, merge gates (human review, agentic review), branch conventions, and guardrails for external systems

When inspecting a repo on the host, use `host_cmd` with narrow read-only commands (the user approves each host command)

## How to configure
- Keep `/harness/main.py` thin; once a project has custom tools or a sandbox, put its setup under `/harness/projects/<id>/` and import it from `main.py`
- Configure a sandbox per project (`activate_skill harness-sandbox`) so tests, linters, and builds run inside the container — only build harness tools for host access, credentials, or approval gates
- Put personal preferences in a user prompt (e.g. `app.append_system_prompt(path=...)`) and repo-specific facts in the project's `prompt_path`
- `activate_skill writing-prompts` before writing any prompt or tool description

## Land and hand off
1. Commit changes in `/harness` and run `validate_harness`
2. Push `origin main` from `/harness` so the user can review the diff and approve the merge gate
3. Once landed, run `reload_harness` so the new projects take effect immediately
4. Summarize what was configured, point out concrete next refinements (sandboxes, tools, skills), and let them know they can start a session in their new project (`cmd + n`) or return to My Harness anytime
