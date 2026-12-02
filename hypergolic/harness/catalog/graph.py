"""The block registry the collectors fill, with relations kept in both directions."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from hypergolic.harness.catalog.schemas import (
    BlockKind,
    BlockRef,
    BlockRelation,
    BuildingBlock,
)

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App


class Graph:
    def __init__(self, app: App) -> None:
        self.app = app
        self.blocks: dict[tuple[str, str], BuildingBlock] = {}
        self._backrefs: dict[tuple[str, str], list[BlockRelation]] = {}

    def has(self, kind: BlockKind, id: str) -> bool:
        return (kind, id) in self.blocks

    def add(self, block: BuildingBlock) -> None:
        self.blocks.setdefault((block.kind, block.id), block)

    def link(self, source: BlockRef, label: str, kind: BlockKind, ids: Iterable[str]) -> list[BlockRelation]:
        """Forward relations from ``source``, recording "used by" on each target."""
        rels = []
        for i in dict.fromkeys(ids):
            back = self._backrefs.setdefault((kind, i), [])
            used_by = BlockRelation(label="used by", ref=source)
            if used_by not in back:
                back.append(used_by)
            rels.append(BlockRelation(label=label, ref=BlockRef(kind=kind, id=i)))
        return rels

    def finish(self) -> list[BuildingBlock]:
        for key, rels in self._backrefs.items():
            block = self.blocks.get(key)
            if block is not None:
                block.relations.extend(rels)
        return list(self.blocks.values())
