from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from hypergolic.output.fields import FieldSpec, Tone


@dataclass(frozen=True)
class Outcome:
    fields: dict[str, FieldSpec] = field(default_factory=dict)
    terminal: bool = True
    failed: bool = False
    tone: Tone = "neutral"
    label: str | None = None
    description: str = ""

    def display_label(self, key: str) -> str:
        return self.label or key.replace("_", " ").capitalize()


@dataclass(frozen=True)
class ParsedOutput:
    outcome: str
    spec: Outcome
    data: dict[str, Any]

    @property
    def terminal(self) -> bool:
        return self.spec.terminal

    @property
    def failed(self) -> bool:
        return self.spec.failed

    def render_text(self) -> str:
        parts: list[str] = [f"## Outcome: {self.spec.display_label(self.outcome)}"]
        for name, fspec in self.spec.fields.items():
            val = self.data.get(name)
            if val is None or val == "" or val == []:
                continue
            heading = fspec.label or name.replace("_", " ").capitalize()
            rendered = _render_field_value(fspec, val)
            if rendered:
                parts.append(f"\n### {heading}\n{rendered}")
        return "\n".join(parts)


def _render_field_value(fspec: FieldSpec, val: Any) -> str:
    if isinstance(val, str):
        if fspec.component == "code":
            return f"```{fspec.language or ''}\n{val}\n```"
        if fspec.component == "file_ref":
            return f"`{val}`"
        return val
    if isinstance(val, list):
        if not val:
            return ""
        if fspec.component in ("file_list", "chips"):
            return "\n".join(f"- `{item}`" if fspec.component == "file_list" else f"- {item}" for item in val)
        if fspec.component == "kv":
            return "\n".join(
                f"- **{item.get('key', '')}**: {item.get('value', '')}"
                for item in val if isinstance(item, dict)
            )
        if fspec.component == "list" and fspec.item is not None:
            return "\n".join(f"- {_render_inline(fspec.item, item)}" for item in val)
        if fspec.component == "table":
            return "\n".join(
                "- " + ", ".join(f"{k}: {v}" for k, v in row.items())
                for row in val if isinstance(row, dict)
            )
        return "\n".join(f"- {item}" for item in val)
    if isinstance(val, dict):
        return _render_inline(fspec, val)
    return str(val)


def _render_inline(fspec: FieldSpec, val: Any) -> str:
    if isinstance(val, dict):
        parts = []
        for k, v in val.items():
            if v is None or v == "":
                continue
            child = fspec.fields.get(k)
            if child and child.component == "file_ref":
                parts.append(f"`{v}`")
            else:
                parts.append(str(v))
        return ": ".join(parts) if len(parts) == 2 else " — ".join(parts)
    if fspec.component == "file_ref":
        return f"`{val}`"
    return str(val)


def _schema_without_description(schema: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in schema.items() if k != "description"}


@dataclass(frozen=True)
class OutputFormat:
    outcomes: dict[str, Outcome]
    renderer: str | None = None

    def __post_init__(self) -> None:
        if not self.outcomes:
            raise ValueError("OutputFormat requires at least one outcome")
        seen_schemas: dict[str, dict[str, Any]] = {}
        for outcome_name, spec in self.outcomes.items():
            if "outcome" in spec.fields:
                raise ValueError(
                    f"Outcome {outcome_name!r} cannot define reserved field 'outcome'"
                )
            for field_name, fspec in spec.fields.items():
                shape = _schema_without_description(fspec.to_json_schema())
                prev = seen_schemas.get(field_name)
                if prev is not None and prev != shape:
                    raise ValueError(
                        f"Field {field_name!r} has conflicting schemas across outcomes"
                    )
                seen_schemas[field_name] = shape

    def to_json_schema(self) -> dict[str, Any]:
        outcome_names = list(self.outcomes.keys())
        outcome_hints: list[str] = []
        for name, spec in self.outcomes.items():
            hint = spec.description or spec.display_label(name)
            lifecycle = "ends turn/session" if spec.terminal else "keeps session open for reply"
            outcome_hints.append(f"{name}: {hint} ({lifecycle})")

        properties: dict[str, Any] = {
            "outcome": {
                "type": "string",
                "enum": outcome_names,
                "description": "; ".join(outcome_hints),
            }
        }

        field_order: list[str] = []
        field_owners: dict[str, list[str]] = {}
        field_specs: dict[str, list[FieldSpec]] = {}
        for outcome_name, spec in self.outcomes.items():
            for field_name, fspec in spec.fields.items():
                if field_name not in field_owners:
                    field_order.append(field_name)
                    field_owners[field_name] = []
                    field_specs[field_name] = []
                field_owners[field_name].append(outcome_name)
                field_specs[field_name].append(fspec)

        required: list[str] = ["outcome"]
        all_count = len(outcome_names)

        for field_name in field_order:
            owners = field_owners[field_name]
            specs = field_specs[field_name]
            primary = specs[0]
            unique_descs = list(dict.fromkeys(s.description for s in specs if s.description))
            desc = " / ".join(unique_descs)
            if len(owners) < all_count:
                scope = ", ".join(owners)
                desc = f"(when outcome is {scope}) {desc}" if desc else f"Only when outcome is {scope}"
            properties[field_name] = primary.to_json_schema(description_override=desc)
            if len(owners) == all_count and all(not s.optional for s in specs):
                required.append(field_name)

        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    def parse(self, text: str) -> ParsedOutput | None:
        raw_text = text.strip()
        if raw_text.startswith("```") and raw_text.endswith("```"):
            raw_text = raw_text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        if not raw_text:
            return None
        try:
            data = json.loads(raw_text)
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        outcome_name = data.get("outcome")
        if not isinstance(outcome_name, str) or outcome_name not in self.outcomes:
            return None
        spec = self.outcomes[outcome_name]
        for field_name, fspec in spec.fields.items():
            if not fspec.optional and data.get(field_name) is None:
                return None
        return ParsedOutput(outcome=outcome_name, spec=spec, data=data)

    def to_ui_spec(self) -> dict[str, Any]:
        return {
            "renderer": self.renderer,
            "outcomes": {
                name: {
                    "label": spec.display_label(name),
                    "terminal": spec.terminal,
                    "failed": spec.failed,
                    "tone": spec.tone,
                    "fields": [fspec.to_ui_spec(fname) for fname, fspec in spec.fields.items()],
                }
                for name, spec in self.outcomes.items()
            },
        }
