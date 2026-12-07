# Code Quality

Judge code by its cost to the next reader and change, against the codebase's patterns

## Gather
- When auditing a tree, sweep with `rg` first; subskills' "the change" means every file in scope
- Sweep until searches yield no new findings
- Trace each candidate's writers and readers across modules and languages
- For suspected dead code or façades, count non-test callers (test-only code is dead)
- When a dead-code tool exists (Python: `uvx vulture`), run it
- Before citing a line, read its context; if a comment, test, or caller explains it, drop the finding
- Take every count from a command you ran
- When claiming something is absent, name the search that came back empty

## Judge
- Rank a design fix that removes several symptoms above each symptom
- Merge sites re-deriving one shape into one finding
- Drop a fix that adds what you'd flag: a single-use helper, wrapper, or abstraction
- Fix with code (a name, type, or signature), not comments

## Report
- Rank findings by harm
- Report at most 7 and offer the rest
- Write one line per finding: `path:line — defect — fix`
- Omit categories with no confirmed finding
