Cite the existing convention (`path:line`) with every finding

## Consistency

- Flag mismatches with sibling code: naming, error handling, import order, file placement, API shapes, test style
- Flag mixed styles across files in scope
- When two patterns coexist without one deprecated, flag fragmentation
- Flag half-migrated patterns

## Duplication

- When the same logic appears 3+ times with a natural abstraction, flag duplication
- Skip 2-occurrence copies, diverging concerns, or abstractions heavier than the duplication

## Reuse Red Flags

- Reimplements an existing helper
- Single-use utilities
- Base classes with one subclass
- "Helper" junk drawers
- Shared modules coupling independent features
- Inheritance where composition is simpler
