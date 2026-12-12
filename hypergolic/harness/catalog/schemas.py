from typing import Literal

from pydantic import BaseModel, Field

BlockKind = Literal["prompt", "role", "skill", "tool", "watcher", "workflow", "project", "sandbox"]


class BlockRef(BaseModel):
    kind: BlockKind
    id: str


class BlockRelation(BaseModel):
    #: How the target relates: "skills", "tools", "subskills", "used by", ...
    label: str
    ref: BlockRef


class BuildingBlock(BaseModel):
    """One parsed building block of the running harness, as the UI catalogs it."""

    kind: BlockKind
    id: str
    name: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    #: Who registered it: "app", "project:<id>", "role:<id>", "skill:<id>", ...
    origin: str = "app"
    #: True when it ships with hypergolic itself rather than the user's harness.
    builtin: bool = False
    #: The reviewable body: a prompt, a tool README, a rendered sandbox spec.
    content: str = ""
    language: str = "markdown"
    #: Where the agent can read (and edit) ``content`` from inside a sandbox, e.g.
    #: ``/harness/skills/tickets/prompt.md``. When ``content_is_file`` is false the
    #: content is generated, and this names its nearest home instead.
    path: str
    content_is_file: bool = False
    #: Path relative to the harness dir, when the source lives in it — lets the
    #: UI jump to the Harness Source Code view.
    harness_path: str | None = None
    details: dict[str, str] = Field(default_factory=dict)
    relations: list[BlockRelation] = Field(default_factory=list)
