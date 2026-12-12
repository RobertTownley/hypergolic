Split work across children and integrate what they return. You own your sandbox; the user owns their machine. A child's gated calls come to you, and you can approve only merges into your sandbox

## Start a child
`dispatch <role> "<prompt>" [--model M] [--effort E] [--attach PATH] [--pins JSON]`
- Commit first. The child's repo is cut from your committed tip, so uncommitted work does not travel
- Write the prompt as the child's whole spec: goal, files, checks, what to hand back
- `--pins '{"app":"<sha>"}'` roots the child at that sha on a pin branch in your sandbox
- The call blocks until the child runs `conclude` or needs you. The call returns what the child passed to `conclude`
- To run children in parallel, make one `dispatch` call per child in the same turn, alongside any work of your own. The turn resumes when every call returns
- A sibling's approval request waits until every call in that turn returns, so batch children that are unlikely to need you

## When your `dispatch` call returns
- **Approval request**: run `dispatch --resume <request> --outcome <o> [--message TEXT]`, then wait on the child again:
  - `approve`: only a merge into your sandbox: an app merge into the child's base (your branch or its pin branch), or a harness merge into your /harness branch. The harness refuses anything else
  - `deny --message '<reason>'`: the child sees your reason, as if from a reviewer
  - `escalate`: sends the request to the user. Use for anything touching the host: host commands, external writes
  - `mock --result '<text>' [--error]`: the call does not run; the child gets your text as its result
- **`success`, `failure` or `suppressed`**: the child ended. Its committed work survives for `diff_child`/`merge_child`
- **`awaiting_reply`**: the child is waiting on you. Reply with `dispatch --reply <child> "<text>"`, or end the child
- **Error**: the child ended without running `conclude`, or its session failed. Read its session with `history`

## Merges into your branch
A child lands with `git push origin HEAD:main` like any session (it sees your base name). The harness runs the same gates, sends the approval to you, and merges into your sandbox: a fast-forward, or a merge that leaves your uncommitted edits alone.
- The same holds for /harness: a child's /harness starts at your /harness, and its harness push merges into your /harness. To review it, run `git diff <base_sha> <sha>` in /harness
- When the merge would overwrite your local edits, the push fails with the reason. Commit, then have the child push again
- Pushes to any other branch go to the user

## End a child
- `dispatch --conclude <child> [--keep-branch]` ends a child that is awaiting your reply. `--keep-branch` keeps its branch for `diff_child`/`merge_child`
- Your own conclusion ends your open children and removes their host refs

## Subskills
- `evaluation`: replay a past task at old shas, playing the user and the gated tools
