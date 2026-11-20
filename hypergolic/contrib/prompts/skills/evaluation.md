Conduct simulated sessions to test whether a harness change would have changed how a past task went. You are the conductor: you start the session, play the user, and answer every gated tool call. Nothing you mock runs on the user's machine

## Set the conditions
Find the source session with `history`: its recorded shas (`sessions.repo_shas`), opening prompt, the user's later replies, and the approval feedback (`tool_approvals` joined to `tool_invocations` on `invocation_id`: denials, inline comments). Then start a child with `evaluate`, the old app sha, and the harness/shared version under test:

`evaluate "<opening prompt>" --project <source project> --tier <source tier> --pins '{"app":"<sha>","harness":"main","shared":"main"}'`

- `evaluate` leaves out the child rules prompt, so the child is a generalist (the default) and acts like a session the user started
- `--project` lets you conduct a session from any project without a conductor there
- Pass a role only when the source session had one. `evaluate` accepts any registered role, including ones you can't `dispatch` (e.g. `reviewer`)
- To replay a dispatched child (e.g. a reviewer), use its parent's opening message to it as the prompt. It won't get the child rules prompt the original had
- A harness pin needs the user's approval
- To test an App setting without a harness commit, add its flag, e.g. `--truncate-token-threshold=90000` (see `evaluate --help`)
- To test a role prompt change without a harness commit, write the whole new prompt to a file in your worktree and pass its relative path, e.g. `--role-prompt eval/reviewer.md`; it replaces the child role's prompt

## Conduct
Before you run the `evaluate` command, `activate_skill conducting-simulations`

## Compare
Put the replay and the source side by side: turns, time, tokens, cost, questions asked, points where the user (or you) had to correct the child, and the final diff. Name what changed and whether the harness change caused it. One run is an anecdote: say so before you conclude
