from __future__ import annotations

from hypergolic.output.fields import ui
from hypergolic.output.format import Outcome, OutputFormat

CHAT_OUTPUT = OutputFormat(
    renderer="chat",
    outcomes={
        "respond": Outcome(
            terminal=False,
            tone="neutral",
            label="Reply",
            description="Respond to the user or ask a follow-up question while keeping the session open",
            fields={
                "message": ui.markdown("Your response in markdown"),
                "options": ui.chips("Optional clickable quick-reply choices", optional=True),
            },
        ),
        "done": Outcome(
            terminal=True,
            tone="success",
            label="Done",
            description="Complete a delegated task and return the final result",
            fields={
                "summary": ui.markdown("Summary of what was accomplished"),
                "files": ui.file_list("Changed or created files", label="Files", optional=True),
            },
        ),
        "blocked": Outcome(
            terminal=True,
            failed=True,
            tone="danger",
            label="Blocked",
            description="Cannot complete the task due to an unresolvable blocker",
            fields={
                "reason": ui.callout("Why the task cannot be completed", tone="danger"),
            },
        ),
    },
)

TASK_OUTPUT = OutputFormat(
    renderer="task",
    outcomes={
        "done": Outcome(
            terminal=True,
            tone="success",
            label="Done",
            description="Task is complete and committed",
            fields={
                "summary": ui.markdown("What was accomplished"),
                "files": ui.file_list("Changed files", label="Files", optional=True),
            },
        ),
        "needs_input": Outcome(
            terminal=False,
            tone="warning",
            label="Needs input",
            description="Clarification or decision needed before continuing",
            fields={
                "question": ui.callout("Question or missing requirement", tone="info"),
                "options": ui.chips("Suggested choices", optional=True),
            },
        ),
        "failed": Outcome(
            terminal=True,
            failed=True,
            tone="danger",
            label="Failed",
            description="Task cannot be completed",
            fields={
                "reason": ui.callout("Why the task failed or what is missing", tone="danger"),
            },
        ),
    },
)

FINDING_RECORD = ui.record(
    {
        "location": ui.file_ref("file:line"),
        "issue": ui.markdown("What is wrong and why it matters"),
    }
)

REVIEW_OUTPUT = OutputFormat(
    renderer="review",
    outcomes={
        "approve": Outcome(
            terminal=True,
            tone="success",
            label="Approve",
            description="Change is sound; non-blocking nits go in suggestions",
            fields={
                "summary": ui.markdown("One sentence on what the change does and what you checked"),
                "suggestions": ui.list_of(
                    FINDING_RECORD,
                    "Non-blocking improvements",
                    label="Suggestions",
                    collapsible=True,
                    hide_empty=True,
                    optional=True,
                ),
            },
        ),
        "request_changes": Outcome(
            terminal=True,
            tone="danger",
            label="Request changes",
            description="Change has blocking issues that must be fixed before landing",
            fields={
                "summary": ui.markdown("One sentence on what the change does"),
                "blocking": ui.list_of(
                    FINDING_RECORD,
                    "Each issue that blocks landing",
                    label="Blocking",
                    tone="danger",
                    hide_empty=True,
                ),
                "suggestions": ui.list_of(
                    FINDING_RECORD,
                    "Non-blocking improvements",
                    label="Suggestions",
                    collapsible=True,
                    hide_empty=True,
                    optional=True,
                ),
            },
        ),
    },
)

RESEARCH_OUTPUT = OutputFormat(
    renderer="research",
    outcomes={
        "findings": Outcome(
            terminal=True,
            tone="info",
            label="Findings",
            description="Answer found with supporting evidence",
            fields={
                "summary": ui.markdown("Direct answer and supporting evidence"),
                "references": ui.file_list("Key files, line numbers, or sources cited", label="References", optional=True),
            },
        ),
        "needs_input": Outcome(
            terminal=False,
            tone="warning",
            label="Needs input",
            description="Clarification needed to continue investigating",
            fields={
                "question": ui.callout("Specific question to clarify the investigation", tone="info"),
                "options": ui.chips("Suggested directions", optional=True),
            },
        ),
        "blocked": Outcome(
            terminal=True,
            failed=True,
            tone="danger",
            label="Blocked",
            description="Cannot find a definitive answer from available sources",
            fields={
                "reason": ui.callout("What could not be determined and the specific question to ask the user", tone="danger"),
            },
        ),
    },
)

EDIT_FINDING_RECORD = ui.record(
    {
        "quote": ui.code("Exact quote from the text"),
        "rule": ui.text("Rule violated", mono=True),
        "rewrite": ui.markdown("Suggested rewrite"),
    }
)

EDITOR_OUTPUT = OutputFormat(
    renderer="editor",
    outcomes={
        "findings": Outcome(
            terminal=False,
            tone="warning",
            label="Findings",
            description="Editorial issues found; keep open for the writer's revision or rebuttal",
            fields={
                "summary": ui.markdown("Brief overview of editorial issues", optional=True),
                "findings": ui.list_of(EDIT_FINDING_RECORD, "Each finding with quote, rule, and rewrite", label="Findings"),
            },
        ),
        "needs_input": Outcome(
            terminal=False,
            tone="info",
            label="Needs context",
            description="Request did not specify where the text appears or who reads it",
            fields={
                "question": ui.callout("What audience or placement context is needed", tone="info"),
            },
        ),
        "done": Outcome(
            terminal=True,
            tone="success",
            label="No issues",
            description="No meaningful issues remain",
            fields={
                "summary": ui.markdown("Confirmation that no meaningful issues remain"),
            },
        ),
    },
)
