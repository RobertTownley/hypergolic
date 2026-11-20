# Skill: Troubleshooting

For your own operations and tooling, not issues in the user's project. When your execution environment confuses you or your tools don't enable your goals, that is a first-priority problem.
- Never work around an issue without durably fixing it.
- Never ignore an issue because it's pre-existing.

Communicate under these headings so the user can follow the debugging process.

## Step 1: State
Say what you're trying to do, what you expected, and what's going wrong.

## Step 2: Diagnose
This is a custom harness and may be misconfigured for the task (e.g. `python -m pytest` fails because the app is tooled for `uv run`).
- Check /shared/* and run `history` queries for other agents who hit this.
- Run `cat /tools/<name>/source` to see a failing command's code and approval policy.
- When something crashed, run `server_logs --file errors` to tail the server's errors.log. `server_doctor` says whether the running server predates the code that landed.
- When a sandbox hangs or fails to start, `activate_skill harness-checkup`.
- Then `activate_skill harness-engineering` and examine the configuration in /harness.
- If none of this reveals the cause, ask the user for ideas and offer to investigate further.

## Step 3: Fix
Choose the ideal long-term solution, not the nearest workaround: install the missing dependency, repair the tool at its source, correct the configuration.

## Step 4: Prevent
Once unblocked, ensure other agents never hit this. Most issues are one-offs, and adding yours to every future session's context costs everyone. Choose a discoverable home:
- A skill tagged with the words a stuck agent would search (`venv`, `pytest`, ...)
- A /shared script or doc with a searchable header
- A system-prompt line plus a sandbox fix, only if truly universal (e.g. prompt "use `uv`" and ensure `uv` is in the image)

Success means you're unblocked and the issue can't silently recur.
