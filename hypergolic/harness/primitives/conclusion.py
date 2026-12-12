"""What a dispatched child hands back through ``conclude``.

A role's ``conclusion_schema`` is one model, or a ``status``-discriminated
union built with :func:`conclusion_schema`. ``success``, ``failure`` and
``suppressed`` end the child; ``awaiting_reply`` keeps it open for
``dispatch --reply``.
"""
from __future__ import annotations

import functools
import operator
from dataclasses import dataclass
from typing import Any, Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, RootModel, create_model

TERMINAL_STATUSES = frozenset({"success", "failure", "suppressed"})
STATUSES = TERMINAL_STATUSES | {"awaiting_reply"}


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Success(_Base):
    """Task complete. Subclass to add the fields your role returns."""

    status: Literal["success"]


class Done(Success):
    summary: str | None = Field(default=None, description="What you accomplished, in markdown")


class Failure(_Base):
    status: Literal["failure"]
    message: str = Field(description="Why the task failed, and what's missing to finish it")


class Suppressed(_Base):
    status: Literal["suppressed"]
    message: str | None = Field(default=None, description="Why you dropped the task")


class AwaitingReply(_Base):
    status: Literal["awaiting_reply"]
    message: str = Field(description="Your reply or question for the parent, in markdown")
    options: list[str] = Field(default_factory=list, description="Suggested replies")


def conclusion_schema(*variants: type[BaseModel]) -> type[BaseModel]:
    if not variants:
        raise ValueError("conclusion_schema needs at least one variant")
    if len(variants) == 1:
        return variants[0]
    union = functools.reduce(operator.or_, variants)
    return create_model("Conclusion", __base__=RootModel, root=(union, Field(discriminator="status")))


DEFAULT_CONCLUSION = conclusion_schema(Done, Failure, Suppressed, AwaitingReply)


def conclusion_variants(schema: type[BaseModel]) -> list[type[BaseModel]]:
    if issubclass(schema, RootModel):
        root = schema.model_fields["root"].annotation
        return [v for v in get_args(root) if isinstance(v, type) and issubclass(v, BaseModel)]
    return [schema]


def variant_statuses(variant: type[BaseModel]) -> tuple[str, ...]:
    field = variant.model_fields.get("status")
    return get_args(field.annotation) if field is not None else ()


def validate_conclusion_schema(schema: type[BaseModel]) -> None:
    variants = conclusion_variants(schema)
    if not variants:
        raise ValueError(f"{schema.__name__} has no conclusion variants")
    statuses: list[str] = []
    for variant in variants:
        found = variant_statuses(variant)
        if not found:
            raise ValueError(f"{variant.__name__} needs a Literal `status` field")
        unknown = set(found) - STATUSES
        if unknown:
            raise ValueError(
                f"{variant.__name__} has unknown status {sorted(unknown)}; use {sorted(STATUSES)}"
            )
        statuses.extend(found)
    if not TERMINAL_STATUSES & set(statuses):
        raise ValueError(f"{schema.__name__} needs a terminal status: {sorted(TERMINAL_STATUSES)}")


@dataclass(frozen=True)
class Conclusion:
    status: str
    data: dict[str, Any]

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    def render(self) -> str:
        return yaml.dump(self.data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000).strip()


def read_conclusion(model: BaseModel) -> Conclusion:
    inner = model.root if isinstance(model, RootModel) else model
    data = inner.model_dump(mode="json", exclude_none=True)
    return Conclusion(status=data["status"], data=data)


def describe_conclusion(schema: type[BaseModel]) -> str:
    lines = ["Pass one of these, chosen by `status`:"]
    for variant in conclusion_variants(schema):
        status = "|".join(variant_statuses(variant))
        fields = [
            f"`{name}`" + ("" if field.is_required() else " (optional)")
            + (f": {field.description}" if field.description else "")
            + _nested_keys(field.annotation)
            for name, field in variant.model_fields.items()
            if name != "status"
        ]
        lines.append(f"- `status: {status}`")
        lines += [f"  - {f}" for f in fields]
    statuses = [s for v in conclusion_variants(schema) for s in variant_statuses(v)]
    ending = [f"`{s}`" for s in statuses if s in TERMINAL_STATUSES]
    if not ending:
        return "\n".join(lines)
    joined = ending[0] if len(ending) == 1 else ", ".join(ending[:-1]) + " and " + ending[-1]
    lines.append(f"\n{joined} {'ends' if len(ending) == 1 else 'end'} your session.")
    if "awaiting_reply" in statuses:
        lines[-1] += " `awaiting_reply` keeps it open for your parent's reply."
    return "\n".join(lines)


def _nested_keys(annotation: Any) -> str:
    candidates = [annotation, *get_args(annotation)]
    model = next((c for c in candidates if isinstance(c, type) and issubclass(c, BaseModel)), None)
    if model is None:
        return ""
    keys = ", ".join(f"`{k}`" for k in model.model_fields)
    return f" (each item has {keys})" if model is not annotation else f" (has {keys})"


class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_presenter)
