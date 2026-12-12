from __future__ import annotations

from collections.abc import Iterable

from hypergolic.harness.catalog.content import generated_body, prompt_body
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.paths import (
    container_path,
    harness_relative,
    is_builtin,
)
from hypergolic.harness.catalog.schemas import BuildingBlock
from hypergolic.harness.primitives.watcher import TotalDeliveryPolicy, Watcher


def _delivery_label(watcher: Watcher) -> str:
    policy = watcher.delivery_policy
    if isinstance(policy, TotalDeliveryPolicy):
        return policy.decision
    return getattr(policy, "__name__", "custom")


def _details(watcher: Watcher, source: str | None) -> dict[str, str]:
    details = {
        "interval": f"{int(watcher.interval.total_seconds())}s",
        "delivery": _delivery_label(watcher),
        "max auto turns": str(watcher.max_auto_turns),
    }
    if source:
        details["source"] = source
    return details


def add_watcher(graph: Graph, watcher: Watcher, origin: str) -> None:
    if graph.has("watcher", watcher.id):
        return
    source = watcher.source_file()
    source_path = container_path(source) if source else None
    has_prompt = bool(
        watcher.prompt or watcher.prompt_path or watcher.prompt_fn or watcher.has_prompt_layers()
    )
    if has_prompt:
        body = prompt_body(watcher, graph.app, "watcher")
    else:
        summary = f"# {watcher.name}\n\n{watcher.description}\n"
        body = generated_body(summary, source_path or f"watcher:{watcher.id} (generated)")
        body.update(
            harness_path=harness_relative(source) if source else None,
            builtin=is_builtin(source),
        )
    graph.add(BuildingBlock(
        kind="watcher",
        id=watcher.id,
        name=watcher.name,
        description=watcher.description,
        tags=list(watcher.tags),
        origin=origin,
        details=_details(watcher, source_path),
        **body,
    ))


def add_watchers(graph: Graph, watchers: Iterable[Watcher], origin: str) -> list[str]:
    ids: list[str] = []
    for w in watchers:
        add_watcher(graph, w, origin)
        ids.append(w.id)
    return ids
