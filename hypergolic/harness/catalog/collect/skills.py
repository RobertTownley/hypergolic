from __future__ import annotations

from collections.abc import Iterable

from hypergolic.harness.catalog.collect.tools import add_tools
from hypergolic.harness.catalog.content import prompt_body
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.schemas import BlockRef, BuildingBlock
from hypergolic.harness.primitives.bundles import Skill


def add_skill(graph: Graph, skill: Skill, origin: str) -> None:
    if graph.has("skill", skill.id):
        return
    ref = BlockRef(kind="skill", id=skill.id)
    tool_ids = add_tools(graph, skill.tools, f"skill:{skill.id}")
    graph.add(BuildingBlock(
        kind="skill", id=skill.id, name=skill.name, description=skill.description,
        tags=list(skill.tags), origin=origin,
        relations=[
            *graph.link(ref, "subskill", "skill", (s.id for s in skill.skills)),
            *graph.link(ref, "tool", "tool", tool_ids),
        ],
        **prompt_body(skill, graph.app, "skill"),
    ))
    add_skills(graph, skill.skills, f"skill:{skill.id}")


def add_skills(graph: Graph, skills: Iterable[Skill], origin: str) -> list[str]:
    ids = []
    for s in skills:
        add_skill(graph, s, origin)
        ids.append(s.id)
    return ids
