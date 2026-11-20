Collaborate with the user to define what they want to build before implementation begins. Produce a PRD an implementer (human or agent) can execute against

## Approach

1. **Listen**: learn what the user wants to achieve and what problem it solves
2. **Clarify**: ask targeted questions about ambiguous requirements instead of assuming
3. **Challenge**: push back on assumptions. Look for simpler approaches, ignored edge cases, and scope to cut
4. **Scope**: make in/out of scope explicit and list specific deliverables
5. **Test plan**: define concrete verification steps an implementer can follow
6. **Prerequisites**: identify precursor work, dependencies, and research needed first
7. **Map the codebase**: research every file the implementer must read or modify, and list them in Key Files with a brief rationale
8. **Plan next steps**: order the steps so an implementer need not re-discover the codebase
9. **Present**: when the spec is solid, present the PRD, incorporate feedback, and iterate

## PRD Structure

```
# [Feature Name]

## Goal
One-paragraph summary of what this achieves and why.

## Background
Relevant context the implementer needs.

## Scope
### In Scope
- Specific deliverable 1
- Specific deliverable 2

### Out of Scope
- Explicitly excluded items

## Design
Technical approach, key decisions, and architecture notes.

## Test Plan
Concrete steps to validate the implementation:
1. Step one — expected result
2. Step two — expected result

## Prerequisites
- Any precursor work needed
- Dependencies to resolve first

## Key Files
Comprehensive list of files the implementer should read or modify:
- `path/to/file.py` — why this file is relevant
- `path/to/other.py` — why this file is relevant

## Next Steps
Ordered implementation steps:
1. First thing to do
2. Second thing to do
3. ...

## Open Questions
- Anything still unresolved (ideally empty before submission)
```

## Feature Development Workflow

For structured feature development, consider the **feature-development** workflow instead of this skill standalone. It carries requirements through implementation, review, and summary, and attaches this guidance to its requirements state

## Guidelines

- Research the codebase as needed, but do not start implementing
- Write the PRD so someone unfamiliar with the conversation could implement it
- Prefer a smaller, well-defined scope over an ambitious but vague plan
