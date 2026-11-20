from __future__ import annotations

from hypergolic.harness.catalog.collect.skills import add_skills
from hypergolic.harness.catalog.collect.tools import add_tools
from hypergolic.harness.catalog.collect.workflows import add_workflows
from hypergolic.harness.catalog.content import prompt_body
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.schemas import BlockRef, BlockRelation, BuildingBlock
from hypergolic.harness.primitives.bundles import Role


def add_role(graph: Graph, role: Role) -> None:
    ref = BlockRef(kind="role", id=role.id)
    scope = f"role:{role.id}"
    graph.add(BuildingBlock(
        kind="role", id=role.id, name=role.name,
        relations=[
            *graph.link(ref, "skill", "skill", add_skills(graph, role.skills, scope)),
            *graph.link(ref, "tool", "tool", add_tools(graph, role.tools, scope)),
            *graph.link(ref, "workflow", "workflow", add_workflows(graph, role.workflows, scope)),
            *(BlockRelation(label="dispatches to", ref=BlockRef(kind="role", id=t))
              for t in role.dispatch_targets),
        ],
        **prompt_body(role, graph.app, "role"),
    ))
