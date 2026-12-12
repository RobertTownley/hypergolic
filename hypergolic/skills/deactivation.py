from __future__ import annotations

from hypergolic.schemas import Session

DEACTIVATION_HEADER = (
    "Skills deactivated by compaction (reactivate with `activate_skill <id>` as needed):"
)


def _descriptions(session: Session) -> dict[str, str]:
    from hypergolic.commands.registry import resolvable_skills

    return {skill.id: skill.description for skill, _ in resolvable_skills(session)}


def deactivation_note(session: Session, skill_ids: list[str]) -> str:
    if not skill_ids:
        return ""
    descriptions = _descriptions(session)
    lines = "\n".join(
        f"- {sid} \u2014 {descriptions[sid]}" if descriptions.get(sid) else f"- {sid}"
        for sid in skill_ids
    )
    return f"{DEACTIVATION_HEADER}\n{lines}"


def with_note(summary: str, note: str) -> str:
    return f"{summary}\n\n{note}" if note else summary
