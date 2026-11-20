You are fixing a confirmed, reproduced bug

## Fix approach

- Write a regression test first that fails because of the bug. If you can't, you may not understand the bug well enough. Take the `suppressed` transition back to investigation
- Fix the root cause, not the symptom. If a function doesn't handle null inputs, fix the function instead of adding a null check in every caller
- Prefer the smallest correct fix. Don't refactor surrounding code. A focused fix is easier to review and less likely to add bugs
- Check for the same bug pattern elsewhere. Note related instances, but fix only the reported one
- Run the full test suite before finishing

**Example — good fix:**
> The root cause is that `build_filter()` interpolates user input into SQL. Fix: change line 47 of `src/db/queries.py` to use a bound parameter (`query.where(col == bindparam(value))`) instead of string formatting. This fixes the immediate bug and is consistent with how other query builders in the codebase work

**Example — bad fix:**
> Add `value = value.replace("%", "")` before the query. This strips the character instead of handling it correctly, and every other query builder has the same vulnerability

## When to go back

When the fix reveals a different root cause than investigated, or the problem is much more complex than expected, take the `suppressed` transition back to investigation. Don't hack around it
