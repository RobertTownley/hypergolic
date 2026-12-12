from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hypergolic.harness.primitives.conclusion import Failure, Success, conclusion_schema


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: str = Field(description="file:line")
    issue: str = Field(description="What is wrong and why it matters")


class Review(Success):
    verdict: Literal["approve", "request_changes"] = Field(
        description="approve when the change is sound; request_changes when it has blocking issues",
    )
    blocking: list[Finding] = Field(default_factory=list, description="Each issue that blocks landing")
    suggestions: list[Finding] = Field(default_factory=list, description="Non-blocking improvements")

    def render(self) -> str:
        verdict = self.verdict.replace("_", " ").upper()
        parts = [f"## Verdict: {verdict}"]
        for title, findings in (("Request changes", self.blocking), ("Suggestions", self.suggestions)):
            if findings:
                parts += ["", f"## {title}", *(f"- `{f.location}`: {f.issue}" for f in findings)]
        return "\n".join(parts)


REVIEW_CONCLUSION = conclusion_schema(Review, Failure)


def parse_review(output: dict[str, Any] | None) -> Review | None:
    if not output or output.get("status") != "success":
        return None
    try:
        return Review.model_validate(output)
    except ValidationError:
        return None
