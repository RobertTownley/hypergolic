from hypergolic.contrib import contrib_path
from hypergolic.contrib.roles.conclusions import (
    EDITOR_CONCLUSION,
    RESEARCH_CONCLUSION,
    TASK_CONCLUSION,
)
from hypergolic.contrib.roles.review import REVIEW_CONCLUSION
from hypergolic.contrib.skills.registry import (
    REVIEWER_SKILLS,
    code_quality_skill,
    git_skill,
    harness_performance_skill,
    history_skill,
    host_skill,
    manage_mcp_skill,
    product_management_skill,
    writing_prompts_skill,
)
from hypergolic.contrib.tools.command import command_tool
from hypergolic.contrib.tools.land import LandTool
from hypergolic.contrib.tools.review import ReviewTool
from hypergolic.contrib.workflows import ALL_CONTRIB_WORKFLOWS
from hypergolic.harness.primitives.bundles import Role

generalist_role = Role(
    id="generalist",
    name="Generalist",
    prompt_path=contrib_path("prompts/roles/generalist.md"),
    tools=[
        command_tool,
        LandTool,
    ],
    skills=[
        git_skill,
        product_management_skill,
        manage_mcp_skill,
        history_skill,
        harness_performance_skill,
        host_skill,
        code_quality_skill,
    ],
    workflows=ALL_CONTRIB_WORKFLOWS,
    dispatch_targets=["generalist", "worker", "researcher", "editor"],
)

worker_role = Role(
    id="worker",
    name="Worker",
    prompt_path=contrib_path("prompts/roles/worker.md"),
    tools=[
        ReviewTool,
        LandTool,
    ],
    conclusion_schema=TASK_CONCLUSION,
)

reviewer_role = Role(
    id="reviewer",
    name="Reviewer",
    prompt_path=contrib_path("prompts/roles/reviewer.md"),
    skills=REVIEWER_SKILLS,
    conclusion_schema=REVIEW_CONCLUSION,
)

researcher_role = Role(
    id="researcher",
    name="Researcher",
    prompt_path=contrib_path("prompts/roles/researcher.md"),
    conclusion_schema=RESEARCH_CONCLUSION,
)

editor_role = Role(
    id="editor",
    name="Editor",
    prompt_path=contrib_path("prompts/roles/editor.md"),
    skills=[writing_prompts_skill],
    max_dispatches_per_session=5,
    conclusion_schema=EDITOR_CONCLUSION,
)

ALL_CONTRIB_ROLES = [
    generalist_role,
    worker_role,
    researcher_role,
    reviewer_role,
    editor_role,
]
