"""Parse the running App into a flat, reviewable catalog of building blocks.

Every block carries its reviewable body (a prompt, a tool README, a sandbox
spec) and the path the agent would read it from inside a sandbox, so a line the
human attaches from the UI names a file the agent can open and edit.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from hypergolic.harness.app.lookup import all_workflows, unique_workflows
from hypergolic.harness.catalog.collect.projects import add_project
from hypergolic.harness.catalog.collect.prompts import add_prompts
from hypergolic.harness.catalog.collect.roles import add_role
from hypergolic.harness.catalog.collect.skills import add_skills
from hypergolic.harness.catalog.collect.tools import add_tools
from hypergolic.harness.catalog.collect.watchers import add_watchers
from hypergolic.harness.catalog.collect.workflows import add_workflows
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.schemas import BuildingBlock

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App

logger = logging.getLogger(__name__)


def build_catalog(app: App) -> list[BuildingBlock]:
    graph = Graph(app)
    # Roles and projects first so shared blocks take the most specific origin.
    steps: list[tuple[str, Callable[[], object]]] = [("prompts", lambda: add_prompts(graph))]
    steps += [(f"role {r.id}", lambda r=r: add_role(graph, r)) for r in app.roles]
    steps += [(f"project {p.id}", lambda p=p: add_project(graph, p)) for p in app.projects]
    steps += [
        ("app skills", lambda: add_skills(graph, app.skills, "app")),
        ("app workflows", lambda: add_workflows(graph, unique_workflows(all_workflows(app)), "app")),
        ("app tools", lambda: add_tools(graph, app.tools, "app")),
        ("app watchers", lambda: add_watchers(graph, app.watchers, "app")),
    ]
    for label, step in steps:
        try:
            step()
        except Exception:
            logger.warning("Building-block catalog skipped %s", label, exc_info=True)
    return graph.finish()
