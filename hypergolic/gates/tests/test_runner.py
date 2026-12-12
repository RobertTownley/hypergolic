from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.contrib.roles.review import Finding, Review
from hypergolic.dispatch.state import DispatchResult
from hypergolic.gates.model import AgenticReview, Check, Parallel
from hypergolic.gates.request import LandRequest
from hypergolic.gates.runner import run_pipeline
from hypergolic.git.sandbox_integrate import RepoSlot, SandboxGitError
from tests._factories import build_session
from tests.helpers.git import FakeGit


def _request(host_repo: Path = Path("/tmp/p")) -> LandRequest:
    from hypergolic.harness.app.state import get_app
    from tests.conftest import make_project

    make_project("proj", "P", str(host_repo))
    session = build_session(sid="R1", project_id="proj", project_path=str(host_repo))
    project = get_app().find_project("proj")
    assert project is not None
    slot = RepoSlot(
        repo="app", workdir="/app", host_repo=host_repo, base_branch="main",
        session_branch="main-R1", ref_scope="proj",
    )
    return LandRequest(
        session=session, project=project, slot=slot, base_sha="b" * 40,
        candidate="c" * 40, candidate_ref="refs/hypergolic/proj/main-R1-candidate",
        message="work", broadcast=AsyncMock(),
    )


async def test_check_passes_and_reports_duration():
    req = _request()
    with patch(
        "hypergolic.git.sandbox_integrate.exec_repo_git", new=AsyncMock(return_value=""),
    ) as ex:
        verdict = await run_pipeline([Check(name="Tests", cmd="pytest -q")], req)
    assert verdict.ok
    assert verdict.lines[0].startswith("✓ Tests (")
    script = ex.call_args[0][2]
    assert "git checkout --quiet FETCH_HEAD" in script
    assert req.candidate_ref in script
    assert "pytest -q" in script


async def test_check_failure_carries_output_tail():
    req = _request()
    with patch(
        "hypergolic.git.sandbox_integrate.exec_repo_git",
        new=AsyncMock(side_effect=SandboxGitError("assert 1 == 2\n1 failed")),
    ):
        verdict = await run_pipeline([Check(name="Tests", cmd="pytest")], req)
    assert not verdict.ok
    assert verdict.lines[0] == "✗ Tests"
    assert "1 failed" in verdict.lines[1]


async def test_parallel_runs_all_and_fails_if_any_fails():
    req = _request()
    calls = []

    async def fake_exec(session, project, script, timeout=0):
        calls.append(script)
        if "lint" in script:
            raise SandboxGitError("nope")
        return ""

    with patch("hypergolic.git.sandbox_integrate.exec_repo_git", new=fake_exec):
        verdict = await run_pipeline([Parallel(
            Check(name="Tests", cmd="pytest"), Check(name="Lint", cmd="lint ."),
        )], req)
    assert not verdict.ok and len(calls) == 2


@pytest.fixture(autouse=True)
def clear_prior_reviews():
    from hypergolic.gates.review import _prior_blocking

    _prior_blocking.clear()
    yield
    _prior_blocking.clear()


@pytest.fixture
def stub_prompt():
    with patch("hypergolic.gates.review._review_prompt", new=AsyncMock(return_value="PROMPT")):
        yield


def _review(verdict: str, **findings: list[Finding]) -> DispatchResult:
    output = Review.model_validate({
        "status": "success", "verdict": verdict,
        "blocking": findings.get("blocking", []), "suggestions": findings.get("suggestions", []),
    }).model_dump(mode="json")
    return DispatchResult(outcome="success", conclusion="status: success", output=output)


@pytest.mark.usefixtures("stub_prompt")
async def test_agentic_review_verdicts():
    req = _request()

    def reviewer(result: DispatchResult):
        return patch("hypergolic.dispatch.runner.dispatch", new=AsyncMock(return_value=result))

    with reviewer(_review("approve", suggestions=[Finding(location="a.py:3", issue="nice work")])):
        verdict = await run_pipeline([AgenticReview()], req)
    assert verdict.ok
    assert "agentic review: approved" in verdict.lines[0]
    assert "nice work" in verdict.lines[1]

    with reviewer(_review("request_changes", blocking=[Finding(location="r.py:9", issue="loses the original exception")])):
        verdict = await run_pipeline([AgenticReview()], req)
    assert not verdict.ok
    assert "requesting changes" in verdict.lines[0]
    assert "`r.py:9`: loses the original exception" in verdict.lines[1]

    with reviewer(DispatchResult(outcome="success", conclusion="looks fine I guess")):
        verdict = await run_pipeline([AgenticReview()], req)
    assert not verdict.ok and "no structured review" in verdict.lines[0]

    with reviewer(DispatchResult(outcome="error", conclusion="Error: Child session failed to conclude")):
        verdict = await run_pipeline([AgenticReview()], req)
    assert not verdict.ok and "reviewer error" in verdict.lines[0]


async def test_agentic_review_prompt_carries_diff_and_focus():
    req = _request()
    seen = {}

    async def fake_dispatch(**kwargs):
        seen["prompt"] = kwargs["content_blocks"][0]["text"]
        seen["description"] = kwargs["description"]
        return _review("approve")

    git = FakeGit({("diff", "--stat"): " w.txt | 1 +", ("diff",): "+w\n"})
    with (
        patch("hypergolic.gates.review.inspect_merge", return_value=None),
        patch("hypergolic.gates.review.git_checked", new=git),
        patch("hypergolic.dispatch.runner.dispatch", new=fake_dispatch),
    ):
        verdict = await run_pipeline([AgenticReview(focus="watch error paths")], req)
    assert verdict.ok
    assert "w.txt" in seen["prompt"]
    assert "watch error paths" in seen["prompt"]
    assert seen["description"] == "Review: work"


async def test_agentic_review_carries_prior_blocking_findings_and_clears_on_approve():
    req = _request()
    prompts: list[str] = []
    verdicts = iter([
        _review("request_changes", blocking=[Finding(location="a.py:12", issue="missing guard")]),
        _review("approve"),
        _review("approve"),
    ])

    async def fake_dispatch(**kwargs):
        prompts.append(kwargs["content_blocks"][0]["text"])
        return next(verdicts)

    git = FakeGit({("diff", "--stat"): " a.py | 1 +", ("diff",): "+x = 1\n"})
    with (
        patch("hypergolic.gates.review.inspect_merge", return_value=None),
        patch("hypergolic.gates.review.git_checked", new=git),
        patch("hypergolic.dispatch.runner.dispatch", new=fake_dispatch),
    ):
        first = await run_pipeline([AgenticReview()], req)
        second = await run_pipeline([AgenticReview()], req)
        third = await run_pipeline([AgenticReview()], req)

    assert not first.ok and second.ok and third.ok
    assert "Prior review findings" not in prompts[0]
    assert "Prior review findings" in prompts[1]
    assert "`a.py:12`: missing guard" in prompts[1]
    assert "Prior review findings" not in prompts[2]


async def test_agentic_review_inlines_large_diff_and_lockfile_fallback():
    req = _request()
    prompts: list[str] = []

    async def fake_dispatch(**kwargs):
        prompts.append(kwargs["content_blocks"][0]["text"])
        return _review("approve")

    large_diff = "+line\n" * 10_000
    with (
        patch("hypergolic.gates.review.inspect_merge", return_value=None),
        patch("hypergolic.gates.review.git_checked", new=FakeGit({
            ("diff", "--stat"): " big.py | 10000 +", ("diff",): large_diff,
        })),
        patch("hypergolic.dispatch.runner.dispatch", new=fake_dispatch),
    ):
        await run_pipeline([AgenticReview()], req)

    with (
        patch("hypergolic.gates.review.inspect_merge", return_value=None),
        patch("hypergolic.gates.review.git_checked", new=FakeGit({
            ("diff", "--stat"): " uv.lock | 10 +", ("diff",): "",
        })),
        patch("hypergolic.dispatch.runner.dispatch", new=fake_dispatch),
    ):
        await run_pipeline([AgenticReview()], req)

    assert large_diff in prompts[0]
    assert "Only lock/generated files changed" in prompts[1]


@pytest.mark.parametrize(("message", "expected"), [
    ("Fix pagination\n\nLonger body", "Review: Fix pagination"),
    ("", "Review"),
    ("x" * 80, "Review: " + "x" * 51 + "…"),
])
def test_review_title(message, expected):
    from hypergolic.gates.review import review_title

    assert review_title(message) == expected


async def test_user_approval_carries_the_candidate_span():
    from types import SimpleNamespace

    from hypergolic.gates.model import UserApproval
    from hypergolic.tools.approval import ApprovalResponse

    req = _request()
    seen = {}

    async def cb(request):
        seen["request"] = request
        return ApprovalResponse(approved=True)

    with patch(
        "hypergolic.gates.user_approval.approval_bus.channel",
        return_value=SimpleNamespace(callback=cb),
    ), patch("hypergolic.gates.user_approval.record_approval"):
        verdict = await run_pipeline([UserApproval()], req)
    assert verdict.ok
    args = seen["request"].tool_input["arguments"]
    assert args["sha"] == req.candidate
    assert args["base_sha"] == req.base_sha
    assert args["branch"] == req.slot.base_branch
    assert not seen["request"].conducted
