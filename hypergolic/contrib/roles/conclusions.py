from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from hypergolic.harness.primitives.conclusion import (
    AwaitingReply,
    Done,
    Failure,
    Success,
    Suppressed,
    conclusion_schema,
)

TASK_CONCLUSION = conclusion_schema(Done, Failure, Suppressed)


class Findings(Success):
    summary: str = Field(description="Direct answer and supporting evidence, in markdown")
    references: list[str] = Field(default_factory=list, description="Key files, line numbers, or sources cited")


class Blocked(Failure):
    suggested_question: str = Field(description="Specific, documentable question the caller should ask the user")


RESEARCH_CONCLUSION = conclusion_schema(Findings, Blocked)


class EditFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote: str = Field(description="Exact quote from the text")
    rule: str = Field(description="Rule violated")
    rewrite: str = Field(description="Suggested rewrite")


class EditorReply(AwaitingReply):
    findings: list[EditFinding] = Field(
        default_factory=list,
        description="Each finding; empty when `message` asks where the text appears or who reads it",
    )


EDITOR_CONCLUSION = conclusion_schema(Done, EditorReply, Failure)
