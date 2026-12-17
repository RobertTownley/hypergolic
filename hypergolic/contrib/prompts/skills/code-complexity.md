## Function-Level

- 10+ decision points; split at 15+
- Nesting 3+ levels deep — flatten with guard clauses
- Many flow breaks (returns, continues, throws)
- 40+ lines — decompose into named steps
- 5+ parameters — group related args into a parameter object
- Interleaved concerns: validation + business logic + I/O in one body

## Structure-Level

- God classes
- Feature envy
- Inheritance 3+ deep — prefer composition
- Circular module dependencies
- Boolean/flag parameters that change behavior — split into two functions
- 10+-case switches or if-chains — replace with a lookup table
