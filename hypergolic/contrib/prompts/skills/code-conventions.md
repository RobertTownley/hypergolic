The codebase's own patterns are the standard. Read the surrounding code before flagging anything, and cite the existing convention (file:line) with every finding

## Consistency

- Does new code match where similar code lives: naming, error handling, import order, file placement, API shapes, test style?
- Is the change internally consistent (not one style in file A, another in file B)?
- When it introduces a new pattern, is the old one deprecated? If not, flag fragmentation
- When it refactors, is the migration complete? Half-migrated patterns are worse than none

## DRY, But Not Prematurely

- Flag duplication when an existing utility already does the job, or the same logic appears 3+ times with a natural abstraction
- Don't flag similar-looking code serving diverging concerns, abstractions more complex than the duplication, or only 2 occurrences. The wrong abstraction is worse than duplication

## Reuse Red Flags

- Reimplements an existing helper (cite it)
- Single-use utilities that should be inlined; base classes with one subclass
- "Helper" junk drawers; shared modules coupling independent features
- Inheritance where composition is simpler
