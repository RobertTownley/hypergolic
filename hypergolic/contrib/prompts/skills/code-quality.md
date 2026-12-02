# Code Quality

Judge code by what it costs the next reader and the next change. The codebase's own patterns are the standard

## Gather
- When auditing a tree rather than a diff, sweep with `rg` first, then read each hit in context. Subskills' "the change" means every file in scope
- Before citing a line, read enough around it to see intent. Drop the finding when a nearby comment, test, or caller explains it
- Take every count from a command you ran
- When claiming something is absent, name the search that came back empty

## Report
- Rank findings by harm. Report at most 7 and offer the rest
- Write one line per finding: `path:line — defect — fix`
- Omit categories with no confirmed finding
- Fix with code, not comments: a name, type, or signature that says it
