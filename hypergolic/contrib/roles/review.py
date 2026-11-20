from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from hypergolic.output.presets import REVIEW_OUTPUT


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: str
    issue: str


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["approve", "request_changes"]
    summary: str
    blocking: list[Finding] = []
    suggestions: list[Finding] = []

    def render(self) -> str:
        verdict = self.outcome.replace("_", " ").upper()
        parts = [f"## Verdict: {verdict}", "", "## Summary", self.summary]
        for title, findings in (("Request changes", self.blocking), ("Suggestions", self.suggestions)):
            if findings:
                parts += ["", f"## {title}", *(f"- `{f.location}`: {f.issue}" for f in findings)]
        return "\n".join(parts)


def parse_review(text: str) -> Review | None:
    parsed = REVIEW_OUTPUT.parse(text)
    if parsed is None:
        return None
    try:
        return Review.model_validate(parsed.data)
    except ValidationError:
        return None
