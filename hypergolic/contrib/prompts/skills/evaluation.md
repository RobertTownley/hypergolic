Conduct simulated sessions to evaluate a harness change or compare models on a past task. You are the conductor: you start the session, play the user, and answer every gated tool call. Nothing you mock runs on the user's machine

## Set the conditions
Find a source session with `history sessions --roots [--model M] [--since 1w]`, and review its later user replies and approval feedback (`tool_approvals` joined to `tool_invocations` on `invocation_id`: denials, inline comments). Then start a replay with `evaluate --replay <session>` (see `evaluate --help` for inherited fields and overrides):

`evaluate --replay <session> [--model <M>] [--pins '{"harness":"main"}']`

- `evaluate` keeps the child open across every turn (default role: `generalist`), so it behaves like a session the user started
- `--project` lets you conduct a session from any project without a conductor there
- `evaluate` accepts any registered role, including ones you can't `dispatch` (e.g. `reviewer`)
- A harness pin needs the user's approval
- To test an App setting without a harness commit, add its flag, e.g. `--truncate-token-threshold=90000` (see `evaluate --help`)
- To test a role prompt change without a harness commit, write the whole new prompt to a file in your workspace and pass its relative path, e.g. `--role-prompt eval/reviewer.md`; it replaces the child role's prompt

## Conduct
Before you run `evaluate`, run `activate_skill conducting-simulations`

## Compare
Run `history compare <source> <replay>` (see `history --help`), then weigh those metrics alongside questions asked, corrections needed, and the final diff. Name what changed and whether the tested change explains it. One run is an anecdote: say so before you conclude
