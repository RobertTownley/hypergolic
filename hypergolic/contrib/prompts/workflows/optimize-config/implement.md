Execute the approved `proposal` artifact in `/harness`. `activate_skill harness-engineering` and follow its landing workflow

- Apply changes in priority order, one logical change at a time
- Edit files in `/harness` with `edit` (or shell redirection for new files) and verify each edit
- When a change fails or behaves unexpectedly, stop and ask the user how to proceed; honor any skips or modifications they request
- Commit, push `origin main` from `/harness` (validates and runs merge gates), and run `reload_harness` once landed (`restart` is only for `hypergolic` package edits)
- Record everything applied, skipped (with reason), and any issues encountered in the `implementation` artifact
