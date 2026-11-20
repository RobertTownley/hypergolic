# The Interface

Hypergolic comes with a powerful UI that serves as the primary mode of interacting with your agent. Some parts will be familiar to those coming from coding agents, others more novel.

## Session Navigation

All Hypergolic work takes place within sessions. Each session runs in its own sandbox with its own conversation history, and previous sessions stay in the right sidebar if you want to pick them back up later.

To start a new session, use `cmd + n` and choose the project, base branch, model tier, and role.

If you're running several sessions in parallel, `cmd + j` jumps to whichever one most needs your attention. Priority runs in order: awaiting approval, idle, error, then still running (concluded and interrupted sessions are skipped, and the most recently updated session breaks ties). It makes it easy to kick off a few threads of work and cycle through them as they surface questions or finish up.

To conclude a session, use `cmd + enter`. This brings up a modal with options for whether you want its work preserved, how you'd rate the session (for analytics), and whether you want to kick off a background `recap` session to review the transcript for harness improvements. After concluding, the UI moves you to the next active session. Dispatched sub-sessions can also conclude themselves when they finish their task.

## The Messages Interface

Most of the time, the right side of the screen is the message ledger of your conversation with the agent, while the left side shows the live diff against the base branch, the session's files, and workspace tabs (`cmd + 1` through `cmd + 7` switch tabs; `cmd + 0` and `cmd + 8` toggle the side panels; `cmd + p` opens the file finder).

Tool calls stream in as the agent works. By default they stay compact so the conversation stays readable, and you can expand any call to inspect its exact inputs and output.

You can also drag images or files straight into the chat input, which is handy for screenshots, UI bugs, diagrams, or stack traces.

## Approvals

Inside its sandbox, the agent can run shell commands and edit files without bothering you. When it tries to cross out of the sandbox (running a host command, pushing code through a merge gate, or invoking a gated custom tool), an approval card appears in the ledger.

You can handle approvals from the keyboard:

- `y` — Approve
- `n` — Deny
- `d` — Deny with a message
- `c` — Open a harness session seeded with that exact tool call so you can adjust its approval policy
- `j` — Toggle between the rendered approval view and raw JSON (when a tool provides a custom view)

Each action key stages the choice and waits for `Enter` to confirm, so it's hard to approve something by accident.

`Tip`: Prefer `d` over bare `n` when you reject something. Giving the agent a sentence on why you said no is usually enough for it to adjust course instead of guessing. And if a safe command keeps prompting you, hit `c` and have the harness session tighten the policy right then.

## Next Steps

- [Harness Engineering](harness-engineering.md)
- [Configuration](configuration.md) — Set up your harness, prompts, and projects
- [Tools](tools.md) — Understand what the assistant can do
- [Advanced Usage](advanced-usage.md) — Custom tools, MCP servers, skills, and roles
