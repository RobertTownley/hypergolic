from typing import Annotated, Any

import pytest
from pydantic import BaseModel

from hypergolic.commands.docs import group_readme
from hypergolic.commands.tree import leaves, problems
from hypergolic.commands.validate import validate_commands
from hypergolic.harness.primitives.approval import ApprovalContext, always
from hypergolic.harness.primitives.flags import Flag, Positional
from hypergolic.harness.primitives.results import CommandResult
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.tool_group import ToolGroup


class View(BaseModel):
    number: Annotated[int, Positional()]
    repo: Annotated[str | None, Flag("-R")] = None


async def _run(_inp, _ctx):
    return CommandResult(stdout="ok\n")


def leaf(tool_id: str, **fields: Any) -> Tool:
    fields.setdefault("run", _run)
    return Tool(id=tool_id, name=tool_id, description=f"{tool_id} it", **fields)


def tree() -> ToolGroup:
    gh = ToolGroup(id="gh", description="GitHub")
    pr = gh.add_group(ToolGroup(id="pr", description="Pull requests", approval="ALLOW"))
    pr.add_tool(leaf("view", input_schema=View))
    pr.add_tool(leaf("merge", approval="REQUIRE_APPROVAL"))
    pr.add_tool(leaf("create", approval=always("DENY", "Use pull_request")))
    gh.add_tool(leaf("version"))
    return gh


def test_leaves_get_dotted_ids_and_the_root_origin():
    gh = tree().model_copy(update={"origin": "skill:github"})
    table = leaves(gh)
    assert sorted(table) == [("gh", "pr", "create"), ("gh", "pr", "merge"), ("gh", "pr", "view"), ("gh", "version")]
    view = table[("gh", "pr", "view")]
    assert view.id == "gh.pr.view"
    assert view.origin == "skill:github"


def test_children_inherit_unset_defaults_and_override_set_ones():
    table = leaves(tree())

    def decide(path):
        return table[path].approval_policy(ApprovalContext(input=None, session=None)).decision

    assert decide(("gh", "pr", "view")) == "ALLOW"
    assert decide(("gh", "pr", "merge")) == "REQUIRE_APPROVAL"
    assert decide(("gh", "pr", "create")) == "DENY"
    assert decide(("gh", "version")) == "REQUIRE_APPROVAL"


def test_leaves_parse_with_the_flag_grammar_and_derive_usage():
    view = leaves(tree())[("gh", "pr", "view")]
    assert view.parse is not None
    assert view.parse(["7", "-R", "o/r"]) == View(number=7, repo="o/r")
    assert view.usage == "gh pr view <number> [--repo|-R REPO]"


def test_constructor_and_add_methods_build_the_same_tree():
    built = ToolGroup(
        id="gh",
        description="GitHub",
        children=[
            ToolGroup(id="pr", description="Pull requests", approval="ALLOW", children=[
                leaf("view", input_schema=View),
                leaf("merge", approval="REQUIRE_APPROVAL"),
                leaf("create", approval=always("DENY", "Use pull_request")),
            ]),
            leaf("version"),
        ],
    )
    assert {p: t.id for p, t in leaves(built).items()} == {p: t.id for p, t in leaves(tree()).items()}


def test_a_runless_leaf_must_be_always_denied():
    gh = ToolGroup(id="gh", description="d", children=[
        Tool(id="create", name="c", description="c", approval=always("DENY", "Use pull_request")),
        Tool(id="merge", name="m", description="m"),
    ])
    assert problems(gh) == ["'gh merge' has no run; give it one or approval=always(\"DENY\", reason)"]


def test_a_runless_leaf_may_inherit_its_denial():
    gh = ToolGroup(id="gh", description="d", approval=always("DENY", "No"), children=[
        Tool(id="create", name="c", description="c"),
    ])
    assert problems(gh) == []


@pytest.mark.parametrize("bad_id", ["pr.view", "pr view", ""])
def test_child_ids_are_single_segments(bad_id):
    with pytest.raises(ValueError, match="one segment"):
        ToolGroup(id="gh", description="d").add_tool(leaf(bad_id))


def test_sibling_ids_are_unique():
    with pytest.raises(ValueError, match="two children"):
        ToolGroup(id="gh", description="d", children=[leaf("a"), leaf("a")])


def test_groups_cannot_run():
    with pytest.raises(ValueError, match="cannot declare run"):
        ToolGroup(id="gh", description="d", run=_run)


def test_a_declared_usage_is_prefixed_with_the_path():
    gh = ToolGroup(id="gh", description="d", children=[leaf("view", usage="<n>", argv=lambda _m: lambda _a: None)])
    assert leaves(gh)[("gh", "view")].usage == "gh view <n>"


def test_an_argv_leaf_without_usage_is_a_validation_problem():
    gh = ToolGroup(id="gh", description="d", children=[leaf("view", argv=lambda _m: lambda _a: None)])
    assert problems(gh) == ["'gh view' declares argv, so it must declare usage"]


def test_an_empty_group_is_a_validation_problem():
    gh = ToolGroup(id="gh", description="d", children=[ToolGroup(id="pr", description="p")])
    assert problems(gh) == ["tool group 'gh pr' has no children"]
    assert "tool group 'gh pr' has no children" in validate_commands([gh])


def test_a_bad_leaf_schema_is_a_validation_problem():
    class Clash(BaseModel):
        a: Annotated[str, Flag("-x")]
        b: Annotated[str, Flag("-x")]

    gh = ToolGroup(id="gh", description="d", children=[leaf("a", input_schema=Clash)])
    assert "reuses or reserves flag names" in problems(gh)[0]


def test_a_runless_denied_leaf_is_documented_as_denied():
    gh = ToolGroup(id="gh", description="d", children=[
        Tool(id="create", name="c", description="Open a PR", approval=always("DENY", "Use pull_request")),
    ])
    assert "- `gh create` \u2014 Open a PR (always denied: Use pull_request)" in group_readme(gh)


def test_group_readme_lists_every_leaf_with_its_resolved_approval():
    text = group_readme(tree())
    assert "- `gh version` \u2014 version it (requires human approval)" in text
    assert "## gh pr" in text
    assert "- `gh pr view <number> [--repo|-R REPO]` \u2014 view it (auto-approved)" in text
    assert "- `gh pr create` \u2014 create it (always denied: Use pull_request)" in text
