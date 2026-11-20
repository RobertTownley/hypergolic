Fix the confirmed bug from the `investigation` artifact

- Write a failing regression test first; if you can't reproduce it, take `suppressed` back to `investigation`
- Fix the root cause with the smallest correct change; don't refactor surrounding code
- Note related instances of the same bug pattern elsewhere, but fix only the reported issue
- Run the full test suite before transitioning
- When fixing reveals a different root cause or much larger scope, take `suppressed` back to `investigation` instead of hacking around it
