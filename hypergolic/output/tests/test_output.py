import json

import pytest

from hypergolic.output import (
    CHAT_OUTPUT,
    EDITOR_OUTPUT,
    RESEARCH_OUTPUT,
    REVIEW_OUTPUT,
    TASK_OUTPUT,
    Outcome,
    OutputFormat,
    ui,
)


def test_output_format_requires_at_least_one_outcome():
    with pytest.raises(ValueError, match="at least one outcome"):
        OutputFormat(outcomes={})


def test_output_format_rejects_reserved_outcome_field():
    with pytest.raises(ValueError, match="reserved field 'outcome'"):
        OutputFormat(
            outcomes={"done": Outcome(fields={"outcome": ui.text("bad")})}
        )


def test_output_format_rejects_conflicting_field_types_across_outcomes():
    with pytest.raises(ValueError, match="conflicting schemas"):
        OutputFormat(
            outcomes={
                "a": Outcome(fields={"data": ui.markdown("text")}),
                "b": Outcome(fields={"data": ui.file_list("files")}),
            }
        )


def test_all_ui_primitives_produce_strict_json_schema_and_ui_spec():
    finding = ui.record({
        "location": ui.file_ref("file:line"),
        "issue": ui.markdown("details"),
    })
    fmt = OutputFormat(
        renderer="custom",
        outcomes={
            "done": Outcome(
                terminal=True,
                tone="success",
                label="Shipped",
                fields={
                    "summary": ui.markdown("Summary"),
                    "note": ui.text("Short note", mono=True, optional=True),
                    "alert": ui.callout("Heads up", tone="warning", optional=True),
                    "severity": ui.badge(["low", "high"], "Severity", tones={"high": "danger"}, optional=True),
                    "snippet": ui.code("Patch", language="python", optional=True),
                    "entry": ui.file_ref("Entrypoint", optional=True),
                    "files": ui.file_list("Changed files", optional=True),
                    "next_steps": ui.chips("Quick replies", optional=True),
                    "stats": ui.kv("Metrics", optional=True),
                    "findings": ui.list_of(finding, "Items", collapsible=True, optional=True),
                    "rows": ui.table({"name": ui.text("Name"), "path": ui.file_ref("Path")}, "Rows", optional=True),
                },
            ),
        },
    )

    schema = fmt.to_json_schema()
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["outcome", "summary"]
    assert schema["properties"]["outcome"]["enum"] == ["done"]
    assert schema["properties"]["severity"]["enum"] == ["low", "high"]
    assert schema["properties"]["stats"]["type"] == "array"
    assert schema["properties"]["stats"]["items"]["additionalProperties"] is False
    assert schema["properties"]["findings"]["items"]["additionalProperties"] is False
    assert schema["properties"]["rows"]["items"]["additionalProperties"] is False

    ui_spec = fmt.to_ui_spec()
    assert ui_spec["renderer"] == "custom"
    done_spec = ui_spec["outcomes"]["done"]
    assert done_spec["label"] == "Shipped"
    assert done_spec["terminal"] is True
    assert done_spec["tone"] == "success"
    components = {f["name"]: f["component"] for f in done_spec["fields"]}
    assert components == {
        "summary": "markdown",
        "note": "text",
        "alert": "callout",
        "severity": "badge",
        "snippet": "code",
        "entry": "file_ref",
        "files": "file_list",
        "next_steps": "chips",
        "stats": "kv",
        "findings": "list",
        "rows": "table",
    }


def test_multi_outcome_schema_requires_only_shared_required_fields():
    review_schema = REVIEW_OUTPUT.to_json_schema()
    assert review_schema["required"] == ["outcome"]
    assert review_schema["properties"]["outcome"]["enum"] == ["approve", "request_changes"]
    assert "summary" not in review_schema["properties"]
    assert "when outcome is request_changes" in review_schema["properties"]["blocking"]["description"]
    assert "when outcome is" not in review_schema["properties"]["suggestions"]["description"]

    fmt = OutputFormat(
        outcomes={
            "pass": Outcome(fields={"note": ui.markdown("Shared note")}),
            "fail": Outcome(fields={"note": ui.markdown("Shared note"), "reason": ui.text("Why")}),
        }
    )
    schema = fmt.to_json_schema()
    assert schema["required"] == ["outcome", "note"]
    assert "when outcome is fail" in schema["properties"]["reason"]["description"]
    assert "when outcome is" not in schema["properties"]["note"]["description"]


def test_parse_accepts_a_fenced_json_reply():
    parsed = REVIEW_OUTPUT.parse('```json\n{"outcome": "approve"}\n```')
    assert parsed is not None and parsed.outcome == "approve"


def test_parse_validates_branch_required_fields():
    ok = REVIEW_OUTPUT.parse(json.dumps({
        "outcome": "approve",
        "suggestions": [{"location": "a.py:1", "issue": "rename"}],
    }))
    assert ok is not None
    assert ok.outcome == "approve"
    assert ok.terminal is True
    assert ok.failed is False
    rendered = ok.render_text()
    assert "## Outcome: Approve" in rendered
    assert "`a.py:1`: rename" in rendered

    # request_changes requires blocking
    missing_blocking = REVIEW_OUTPUT.parse(json.dumps({
        "outcome": "request_changes",
    }))
    assert missing_blocking is None

    # invalid outcome / non-json
    assert REVIEW_OUTPUT.parse("plain text") is None
    assert REVIEW_OUTPUT.parse(json.dumps({"outcome": "unknown"})) is None


def test_builtin_presets_lifecycle_flags():
    assert CHAT_OUTPUT.outcomes["respond"].terminal is False
    assert CHAT_OUTPUT.outcomes["done"].terminal is True
    assert CHAT_OUTPUT.outcomes["blocked"].failed is True

    assert set(TASK_OUTPUT.outcomes) == {"done", "failed"}
    assert TASK_OUTPUT.outcomes["done"].terminal is True
    assert TASK_OUTPUT.outcomes["done"].failed is False
    assert TASK_OUTPUT.outcomes["failed"].terminal is True
    assert TASK_OUTPUT.outcomes["failed"].failed is True

    assert set(RESEARCH_OUTPUT.outcomes) == {"findings", "blocked"}
    assert RESEARCH_OUTPUT.outcomes["findings"].terminal is True
    assert RESEARCH_OUTPUT.outcomes["blocked"].terminal is True
    assert RESEARCH_OUTPUT.outcomes["blocked"].failed is True
    assert "suggested_question" in RESEARCH_OUTPUT.outcomes["blocked"].fields

    assert EDITOR_OUTPUT.outcomes["findings"].terminal is False
    assert EDITOR_OUTPUT.outcomes["needs_input"].terminal is False
    assert EDITOR_OUTPUT.outcomes["done"].terminal is True
