Execute the approved `proposal` artifact in `/harness`. `activate_skill harness-engineering` and follow its landing workflow

- Apply changes in priority order, one logical change at a time
- Edit files in `/harness` with `edit` (or shell redirection for new files) and verify each edit
- Run `validate_harness` after changing `/harness/main.py` or registrations
- When a change fails or behaves unexpectedly, stop and ask the user how to proceed; honor any skips or modifications they request
- Commit, push `origin main` from `/harness` (runs merge gates), and run `reload_harness` once landed (`restart` is only for `hypergolic` package edits)
- Record everything applied, skipped (with reason), and any issues encountered in the `implementation` artifact
