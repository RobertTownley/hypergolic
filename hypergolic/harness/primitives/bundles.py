from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator

from hypergolic.harness.primitives.conclusion import validate_conclusion_schema
from hypergolic.harness.primitives.prompts import (
    PromptMixin,
    validate_prompt_exclusivity,
)
from hypergolic.harness.primitives.tool import Tool, ToolRegistryMixin
from hypergolic.json_types import JsonObject
from hypergolic.tools.approval_view import ApprovalView

__all__ = [
    "OutputSchema",
    "Role",
    "Skill",
    "Workflow",
    "WorkflowState",
    "own_skill",
    "own_workflow",
    "resolve_prompt",
    "validate_prompt_exclusivity",
]


class OutputSchema(BaseModel):
    model_config = {"populate_by_name": True, "arbitrary_types_allowed": True}

    outcome: str
    artifact_id: str | None = None
    requires_approval: bool = False
    approval_view: ApprovalView | None = None
    schema_def: JsonObject = Field(alias="schema")
    next_state: str | None = None


class Skill(ToolRegistryMixin, PromptMixin):
    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    tools: list[Tool] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class WorkflowState(ToolRegistryMixin, PromptMixin):
    id: str
    name: str
    truncate_on_entry: bool = False
    include_artifacts: list[str] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    tools: list[Tool] = Field(default_factory=list)
    output_schemas: list[OutputSchema] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class Workflow(ToolRegistryMixin, PromptMixin):
    id: str
    name: str
    description: str
    initial_state: str
    states: list[WorkflowState] = Field(default_factory=list)
    tools: list[Tool] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)

    model_config = {"arbitrary_types_allowed": True}


class Role(ToolRegistryMixin, PromptMixin):
    id: str
    name: str
    skills: list[Skill] = Field(default_factory=list)
    tools: list[Any] = Field(default_factory=list)
    workflows: list[Workflow] = Field(default_factory=list)
    dispatch_targets: list[str] = Field(default_factory=list)
    max_dispatches_per_session: int | None = None
    conclusion_schema: type[BaseModel] | None = None

    model_config = {"arbitrary_types_allowed": True}

    @model_validator(mode="after")
    def _validate_conclusion(self) -> Role:
        if self.conclusion_schema is not None:
            validate_conclusion_schema(self.conclusion_schema)
        return self


def own_skill(skill: Skill, memo: dict[int, Skill] | None = None) -> Skill:
    if memo is not None and id(skill) in memo:
        return memo[id(skill)]
    copied = skill.model_copy(
        update={
            "tools": list(skill.tools),
            "skills": [own_skill(child, memo) for child in skill.skills],
        }
    )
    if memo is not None:
        memo[id(skill)] = copied
    return copied


def own_workflow(workflow: Workflow, memo: dict[int, Skill] | None = None) -> Workflow:
    return workflow.model_copy(
        update={
            "tools": list(workflow.tools),
            "skills": [own_skill(s, memo) for s in workflow.skills],
            "states": [
                st.model_copy(
                    update={
                        "tools": list(st.tools),
                        "skills": [own_skill(s, memo) for s in st.skills],
                        "output_schemas": list(st.output_schemas),
                    }
                )
                for st in workflow.states
            ],
        }
    )


def _resolve_base_prompt(obj: Any, app: Any) -> str | None:
    if hasattr(obj, "prompt_fn") and obj.prompt_fn is not None:
        return obj.prompt_fn(app)
    if hasattr(obj, "prompt") and obj.prompt is not None:
        return obj.prompt
    if hasattr(obj, "prompt_path") and obj.prompt_path is not None:
        path = Path(obj.prompt_path).expanduser()
        if path.exists():
            return path.read_text()
    return None


def resolve_prompt(obj: Any, app: Any) -> str | None:
    """Resolve prompt content from prompt_fn, prompt, or prompt_path, plus any layers."""
    if not isinstance(obj, PromptMixin) or not obj.has_prompt_layers():
        return _resolve_base_prompt(obj, app)

    raw_parts: list[str] = [layer.read() for layer in obj._prepended_prompts]
    base = _resolve_base_prompt(obj, app)
    if base is not None:
        raw_parts.append(base)
    raw_parts.extend(layer.read() for layer in obj._appended_prompts)

    non_empty = [p for p in raw_parts if p]
    if not non_empty:
        return "" if raw_parts else None
    return "\n\n".join([*(p.rstrip() for p in non_empty[:-1]), non_empty[-1]])


Skill.model_rebuild()
