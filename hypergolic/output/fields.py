from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Tone = Literal["neutral", "info", "success", "warning", "danger"]


@dataclass(frozen=True)
class FieldSpec:
    component: str
    description: str = ""
    label: str | None = None
    optional: bool = False
    tone: Tone | None = None
    mono: bool = False
    language: str | None = None
    values: tuple[str, ...] = ()
    tones: dict[str, Tone] = field(default_factory=dict)
    collapsible: bool = False
    hide_empty: bool = False
    item: FieldSpec | None = None
    fields: dict[str, FieldSpec] = field(default_factory=dict)

    def to_json_schema(self, *, description_override: str | None = None) -> dict[str, Any]:
        desc = description_override if description_override is not None else self.description
        schema: dict[str, Any]

        if self.component in ("markdown", "text", "callout", "code", "file_ref"):
            schema = {"type": "string"}
        elif self.component == "badge":
            schema = {"type": "string", "enum": list(self.values)}
        elif self.component in ("file_list", "chips"):
            schema = {"type": "array", "items": {"type": "string"}}
        elif self.component == "kv":
            schema = {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string"},
                        "value": {"type": "string"},
                    },
                    "required": ["key", "value"],
                    "additionalProperties": False,
                },
            }
        elif self.component == "record":
            properties = {k: v.to_json_schema() for k, v in self.fields.items()}
            required = [k for k, v in self.fields.items() if not v.optional]
            schema = {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            }
        elif self.component == "list":
            if self.item is None:
                raise ValueError("list FieldSpec requires an item FieldSpec")
            schema = {"type": "array", "items": self.item.to_json_schema()}
        elif self.component == "table":
            properties = {k: v.to_json_schema() for k, v in self.fields.items()}
            required = [k for k, v in self.fields.items() if not v.optional]
            schema = {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
            }
        else:
            raise ValueError(f"Unknown output field component: {self.component!r}")

        if desc:
            schema["description"] = desc
        return schema

    def to_ui_spec(self, name: str | None = None) -> dict[str, Any]:
        spec: dict[str, Any] = {"component": self.component}
        if name is not None:
            spec["name"] = name
        if self.label is not None:
            spec["label"] = self.label
        if self.optional:
            spec["optional"] = True
        if self.tone is not None:
            spec["tone"] = self.tone
        if self.mono:
            spec["mono"] = True
        if self.language is not None:
            spec["language"] = self.language
        if self.values:
            spec["values"] = list(self.values)
        if self.tones:
            spec["tones"] = dict(self.tones)
        if self.collapsible:
            spec["collapsible"] = True
        if self.hide_empty:
            spec["hide_empty"] = True
        if self.item is not None:
            spec["item"] = self.item.to_ui_spec()
        if self.fields:
            spec["fields"] = [v.to_ui_spec(k) for k, v in self.fields.items()]
        return spec


class _UIBuilder:
    def markdown(
        self,
        description: str = "",
        *,
        label: str | None = None,
        optional: bool = False,
    ) -> FieldSpec:
        return FieldSpec(component="markdown", description=description, label=label, optional=optional)

    def text(
        self,
        description: str = "",
        *,
        label: str | None = None,
        mono: bool = False,
        optional: bool = False,
    ) -> FieldSpec:
        return FieldSpec(component="text", description=description, label=label, mono=mono, optional=optional)

    def callout(
        self,
        description: str = "",
        *,
        tone: Tone = "info",
        label: str | None = None,
        optional: bool = False,
    ) -> FieldSpec:
        return FieldSpec(component="callout", description=description, tone=tone, label=label, optional=optional)

    def badge(
        self,
        values: list[str] | tuple[str, ...],
        description: str = "",
        *,
        tones: dict[str, Tone] | None = None,
        label: str | None = None,
        optional: bool = False,
    ) -> FieldSpec:
        if not values:
            raise ValueError("badge requires at least one value")
        return FieldSpec(
            component="badge",
            description=description,
            values=tuple(values),
            tones=dict(tones or {}),
            label=label,
            optional=optional,
        )

    def code(
        self,
        description: str = "",
        *,
        language: str | None = None,
        label: str | None = None,
        optional: bool = False,
    ) -> FieldSpec:
        return FieldSpec(
            component="code",
            description=description,
            language=language,
            label=label,
            optional=optional,
        )

    def file_ref(
        self,
        description: str = "",
        *,
        label: str | None = None,
        optional: bool = False,
    ) -> FieldSpec:
        return FieldSpec(component="file_ref", description=description, label=label, optional=optional)

    def file_list(
        self,
        description: str = "",
        *,
        label: str | None = None,
        optional: bool = False,
        hide_empty: bool = True,
    ) -> FieldSpec:
        return FieldSpec(
            component="file_list",
            description=description,
            label=label,
            optional=optional,
            hide_empty=hide_empty,
        )

    def chips(
        self,
        description: str = "",
        *,
        label: str | None = None,
        optional: bool = False,
        hide_empty: bool = True,
    ) -> FieldSpec:
        return FieldSpec(
            component="chips",
            description=description,
            label=label,
            optional=optional,
            hide_empty=hide_empty,
        )

    def kv(
        self,
        description: str = "",
        *,
        label: str | None = None,
        optional: bool = False,
        hide_empty: bool = True,
    ) -> FieldSpec:
        return FieldSpec(
            component="kv",
            description=description,
            label=label,
            optional=optional,
            hide_empty=hide_empty,
        )

    def record(
        self,
        fields: dict[str, FieldSpec],
        description: str = "",
        *,
        label: str | None = None,
        optional: bool = False,
    ) -> FieldSpec:
        if not fields:
            raise ValueError("record requires at least one field")
        return FieldSpec(
            component="record",
            description=description,
            fields=dict(fields),
            label=label,
            optional=optional,
        )

    def list_of(
        self,
        item: FieldSpec,
        description: str = "",
        *,
        label: str | None = None,
        tone: Tone | None = None,
        collapsible: bool = False,
        hide_empty: bool = True,
        optional: bool = False,
    ) -> FieldSpec:
        return FieldSpec(
            component="list",
            description=description,
            item=item,
            label=label,
            tone=tone,
            collapsible=collapsible,
            hide_empty=hide_empty,
            optional=optional,
        )

    def table(
        self,
        columns: dict[str, FieldSpec],
        description: str = "",
        *,
        label: str | None = None,
        hide_empty: bool = True,
        optional: bool = False,
    ) -> FieldSpec:
        if not columns:
            raise ValueError("table requires at least one column")
        return FieldSpec(
            component="table",
            description=description,
            fields=dict(columns),
            label=label,
            hide_empty=hide_empty,
            optional=optional,
        )


ui = _UIBuilder()
