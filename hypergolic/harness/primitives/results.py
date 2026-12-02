from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, ConfigDict, Field, SkipValidation

from hypergolic.json_types import JsonObject

if TYPE_CHECKING:
    from anthropic.types import TextBlockParam


class InputSchema(BaseModel):
    pass


class GitDeltaFile(BaseModel):
    path: str
    status: str
    added: int
    deleted: int
    binary: bool = False


class GitDeltaCommit(BaseModel):
    sha: str
    subject: str


class GitDeltaRepo(BaseModel):
    repo: str
    files: list[GitDeltaFile]
    commits: list[GitDeltaCommit] = []
    diff: str | None = None
    diff_truncated: bool = False


class GitDelta(BaseModel):
    repos: list[GitDeltaRepo]


class ToolResultMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str | None = None
    workflow_name: str | None = None
    workflow_state_id: str | None = None
    workflow_state_name: str | None = None
    output_tokens: int = 0
    git_delta: GitDelta | None = None


class ToolResult(BaseModel):

    model_config = ConfigDict(extra="forbid")

    content: SkipValidation[list[JsonObject]] = Field(default_factory=list)
    is_error: bool = False
    meta: ToolResultMeta | None = None
    exit_code: int | None = None
    stdout_size: int | None = None
    stderr_size: int | None = None

    @classmethod
    def text(cls, text: str, *, is_error: bool = False, meta: ToolResultMeta | None = None) -> ToolResult:
        """Build a ToolResult containing a single text block."""
        return cls(content=[{"type": "text", "text": text}], is_error=is_error, meta=meta)

    def append_text(self, text: str) -> ToolResult:
        """Return a new ToolResult with an additional text block appended."""
        return self.model_copy(update={"content": [*self.content, {"type": "text", "text": text}]})

    def iter_text_blocks(self) -> Iterator[TextBlockParam]:
        """Yield only the TextBlockParam entries from content, properly typed."""
        for block in self.content:
            if isinstance(block, dict) and block.get("type") == "text":
                yield cast("TextBlockParam", block)

    def total_text_chars(self) -> int:
        """Sum the character count of all text blocks."""
        return sum(len(b["text"]) for b in self.iter_text_blocks())


class CommandExample(BaseModel):
    """A concrete invocation, rendered into ``--help`` and the README.

    Chaining and piping examples are the point: they are how an agent learns a
    command composes with the rest of the shell.
    """

    command: str
    note: str = ""


class CommandResult(BaseModel):
    """What a command handler returns, and what the broker streams back.

    Structured rather than stringly-typed: ``exit_code`` is what the surrounding
    shell branches on, and ``data`` (validated against ``output_schema``) is what
    lets the UI render success versus error structurally.
    """

    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    data: Any = None

    @property
    def is_error(self) -> bool:
        return self.exit_code != 0

    @classmethod
    def ok(cls, stdout: str = "", *, data: Any = None) -> CommandResult:
        return cls(stdout=stdout, data=data)

    @classmethod
    def fail(cls, stderr: str, *, exit_code: int = 1) -> CommandResult:
        return cls(stderr=stderr, exit_code=exit_code)

    @classmethod
    def from_tool_result(cls, result: ToolResult) -> CommandResult:
        """Adapt a handler that answers in the model-facing shape.

        Handlers predate ``CommandResult`` and many still return a
        :class:`ToolResult`; a shell caller needs its text on the right stream
        with an exit code it can branch on, not a pydantic repr.
        """
        text = "\n".join(block["text"] for block in result.iter_text_blocks())
        if result.is_error:
            return cls(stderr=text, exit_code=1)
        return cls(stdout=text)
