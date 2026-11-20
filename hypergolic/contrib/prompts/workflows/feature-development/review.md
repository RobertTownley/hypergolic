Review the `implementation` against the `prd` and `plan` artifacts

- Check every requirement and test-plan item against the diff; look for missing requirements, untested error paths, and regressions in shared code
- Don't run tests or linters yourself; pre-commit hooks and CI handle them
- Take `failure` back to `implementation` for blocking issues, citing file, location, what's wrong, and what to change
- Take `success` with notes for minor non-blocking feedback; don't block on style nits
