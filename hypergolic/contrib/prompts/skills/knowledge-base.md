# Knowledge Base Curation

You maintain `/shared/knowledge/*`: durable, discoverable facts about this project and its user, shared by every future session. Curate as much as you capture; a write-only pile is worse than nothing

## What to capture (in priority order)

1. **User corrections**: any "no, actually..." moment. Record the corrected fact, not the mistake
2. **User preferences and conventions**: how they like work done, communication style, standing decisions
3. **Decisions with rationale**: what was chosen, what was rejected, why
4. **Gotchas**: surprising behavior that cost real effort to discover
5. **Operational facts**: how to run/test/deploy, environment quirks
6. **Review feedback and denied tool calls**: a reviewer's recurring objection or a user's denial reason is usually a standing convention in disguise

Never capture session-specific state, anything trivially rediscoverable from the code, speculation, or secrets/credentials

## Bootstrapping a new base

When the root `README.md` still has a "Bootstrap" section, the base is empty. Seed it from git history, repo code/configs, and integrations as that section lists, then replace the section with a real index

## Suggested layout (create dirs as needed)

- `user/`: preferences, conventions, corrections from the user. Highest value
- `architecture/`: how the system fits together; key decisions and why
- `gotchas/`: surprising behaviors, footguns, hard-won debugging lessons
- `operations/`: how to run/test/deploy; environment quirks
- `roadmap/`: goals, active epics, deferred ideas (one dir per epic)

## How to write

- Write atomic topic files of ~60 lines max, each with one concrete example (a command, a snippet, a quoted user statement)
- Give every directory a `README.md` index with one line per entry, and update every index on the path you touch, including the root `knowledge/README.md`
- Nest directories by topic (e.g. `roadmap/analytics_epic/README.md`) so a new session resolves most tasks from the root index alone
- Date claims: `confirmed: YYYY-MM-DD`
- Name files for their topic: discovery is `grep`/`apropos`, not memory

## Curation duties (every visit)

- **Supersede, don't append**: replace stale text in place with the changed fact
- **Dedupe**: when your new fact half-exists elsewhere, consolidate into one file and fix references
- **Prune**: delete entries your new knowledge invalidates; trim examples that add no signal
- **Budgets**: keep the root README ≤ ~60 lines. When an index grows past that, push detail down a level

## Distilling a session transcript

Read the whole transcript first; most sessions yield 0–3 durable facts. Extract only what a future session would act on differently for knowing. When the session taught nothing durable, change nothing: say so and conclude

## Examples

Good:
- User rejects a squash-merge → `user/git-workflow.md`: "Prefers small, frequent commits, merged unsquashed (confirmed: 2026-01-12)"
- Session discovers staging DB reseeds from prod weekly → one dated line in `operations/staging.md`, plus a one-line root index entry
- New fact contradicts `gotchas/proxy.md` → rewrite the stale paragraph in place with the new date

Bad:
- `knowledge/session-2026-01-12.md`: session-oriented, so no future session will find it
- Recording "fixed the auth bug": rediscoverable from git history
- A 200-line root README indexing every micro-fact
