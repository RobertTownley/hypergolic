from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: str = Field(description="file:line")
    issue: str = Field(description="What is wrong and why it matters")


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["APPROVE", "REQUEST_CHANGES"] = Field(
        description="APPROVE: sound, nits go in suggestions. REQUEST_CHANGES: blocking issues",
    )
    summary: str = Field(description="One sentence on what the change does; for APPROVE, also what you checked")
    blocking: list[Finding] = Field(description="Each issue that blocks landing; empty unless REQUEST_CHANGES")
    suggestions: list[Finding] = Field(description="Non-blocking improvements")

    def render(self) -> str:
        parts = [f"## Verdict: {self.verdict.replace('_', ' ')}", "", "## Summary", self.summary]
        for title, findings in (("Request changes", self.blocking), ("Suggestions", self.suggestions)):
            if findings:
                parts += ["", f"## {title}", *(f"- `{f.location}`: {f.issue}" for f in findings)]
        return "\n".join(parts)


def parse_review(text: str) -> Review | None:
    try:
        return Review.model_validate_json(text)
    except ValidationError:
        return None
