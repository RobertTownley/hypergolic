# Code Quality

Judge code by what it costs the next reader and the next change. The codebase's own patterns are the standard

## Gather
- When auditing a tree rather than a diff, sweep with `rg` first, then read each hit in context. Subskills' "the change" means every file in scope
- Keep sweeping until new searches stop turning up findings
- Trace each candidate across modules and languages: who writes the value, who reads it back. Several sites re-deriving one shape is one finding
- When code might be dead or a façade, count its callers. Code only tests call is dead. When the language has a dead-code tool (Python: `uvx vulture`), run it
- Before citing a line, read enough around it to see intent. Drop the finding when a nearby comment, test, or caller explains it
- Take every count from a command you ran
- When claiming something is absent, name the search that came back empty

## Judge
- Rank a design fix that removes several symptoms above each symptom
- Drop a fix that adds what you'd flag: a helper class, wrapper, or abstraction with one use

## Report
- Rank findings by harm. Report at most 7 and offer the rest
- Write one line per finding: `path:line — defect — fix`
- Omit categories with no confirmed finding
- Fix with code, not comments: a name, type, or signature that says it
