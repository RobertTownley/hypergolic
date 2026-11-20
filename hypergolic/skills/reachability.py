"""Which skills a session can activate *now*.

Subskills build on their parent's prompt, so activating a subskill directly
(say, via `apropos`) loads its unactivated ancestors first, so depth never
arrives without the context the parent establishes.
"""

from __future__ import annotations

from hypergolic.harness.primitives.bundles import Skill

SKILL_ORIGIN = "skill:"


def parent_of(origin: str) -> str | None:
    return origin[len(SKILL_ORIGIN):] if origin.startswith(SKILL_ORIGIN) else None


def missing_ancestors(
    skill_id: str, pairs: list[tuple[Skill, str]], activated: set[str]
) -> list[str]:
    """Unactivated ancestors of *skill_id*, outermost first; [] if reachable.

    A skill with several parents is reachable once any of them is activated;
    otherwise the chain follows its first parent.
    """
    parents: dict[str, list[str | None]] = {}
    for skill, origin in pairs:
        parents.setdefault(skill.id, []).append(parent_of(origin))
    chain: list[str] = []
    current = skill_id
    while True:
        options = parents.get(current, [None])
        if None in options or any(p in activated for p in options):
            break
        parent = options[0]
        if parent is None or parent in chain:
            break
        chain.append(parent)
        current = parent
    return list(reversed(chain))


def reachable(pairs: list[tuple[Skill, str]], activated: set[str]) -> list[tuple[Skill, str]]:
    """Top-level skills, plus subskills whose parent is activated."""
    return [
        (skill, origin) for skill, origin in pairs
        if (parent := parent_of(origin)) is None or parent in activated
    ]
