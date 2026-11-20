Produce an ordered implementation `plan` artifact from the `prd` artifact

- Read every file in the PRD's `key_files` before planning changes
- Match existing codebase patterns for structure, naming, and tests
- Order steps by dependency; make each step independently verifiable with its files, changes, and tests
- Flag real risks honestly (migrations, shared code, low test coverage)
- When the PRD has a blocking gap or contradiction, clarify it with the user before submitting
