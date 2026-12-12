from __future__ import annotations

import asyncio
import time
from collections import OrderedDict

from hypergolic.contrib.roles.review import Finding, parse_review
from hypergolic.contrib.tools.diff_format import EXCLUDED_NOTE, EXCLUDED_PATHSPECS
from hypergolic.gates.model import AgenticReview
from hypergolic.gates.request import GateVerdict, LandRequest, passed
from hypergolic.git.commands import git_checked
from hypergolic.git.merge_commit import (
    MergeInfo,
    clean_merge_summary,
    combined_patch,
    inspect_merge,
)

MAX_LISTED_MERGE_COMMITS = 100
MAX_REVIEW_TITLE_CHARS = 60
_MAX_PRIOR_ENTRIES = 256

_prior_blocking: OrderedDict[tuple[str, str, str], list[Finding]] = OrderedDict()


def _prior_key(gate: AgenticReview, req: LandRequest) -> tuple[str, str, str]:
    return (req.session.id, str(req.slot.repo), gate.focus)


def _record_prior(key: tuple[str, str, str], findings: list[Finding]) -> None:
    if not findings:
        _prior_blocking.pop(key, None)
        return
    _prior_blocking[key] = list(findings)
    _prior_blocking.move_to_end(key)
    while len(_prior_blocking) > _MAX_PRIOR_ENTRIES:
        _prior_blocking.popitem(last=False)


async def run_agentic_review(gate: AgenticReview, req: LandRequest) -> GateVerdict:
    from hypergolic.contrib.tools.dispatch import DISPATCH_PROMPT
    from hypergolic.dispatch.runner import dispatch

    started = time.monotonic()
    key = _prior_key(gate, req)
    prior = _prior_blocking.get(key)
    try:
        prompt = await _review_prompt(gate, req, prior_blocking=prior)
    except Exception as exc:
        return GateVerdict(ok=False, lines=[f"✗ {gate.label}: {exc}"])
    result = await dispatch(
        parent_session_id=req.session.id,
        content_blocks=[{"type": "text", "text": prompt}],
        dispatch_prompt=DISPATCH_PROMPT,
        broadcast=req.broadcast,
        role="reviewer",
        model=gate.model,
        description=review_title(req.message),
    )
    if result.outcome != "success":
        return GateVerdict(ok=False, lines=[
            f"✗ {gate.label}: reviewer {result.outcome}", result.conclusion,
        ])
    review = parse_review(result.output)
    if review is None:
        return GateVerdict(ok=False, lines=[
            f"✗ {gate.label}: reviewer returned no structured review", result.conclusion,
        ])
    if review.verdict == "request_changes":
        _record_prior(key, review.blocking)
        return GateVerdict(ok=False, lines=[f"✗ {gate.label}: requesting changes", review.render()])
    _prior_blocking.pop(key, None)
    return GateVerdict(ok=True, lines=[passed(f"{gate.label}: approved", started), review.render()])


def review_title(message: str) -> str:
    subject = (message.strip().splitlines() or [""])[0].strip()
    title = f"Review: {subject}" if subject else "Review"
    if len(title) <= MAX_REVIEW_TITLE_CHARS:
        return title
    return title[:MAX_REVIEW_TITLE_CHARS - 1].rstrip() + "…"


async def _review_prompt(
    gate: AgenticReview,
    req: LandRequest,
    *,
    prior_blocking: list[Finding] | None = None,
) -> str:
    merge = await asyncio.to_thread(
        inspect_merge, req.slot.host_repo, req.candidate,
        target_branch=req.slot.base_branch, root_branch=req.session.base_branch,
    )
    sections = [
        "Review this merge candidate before it lands on "
        f"`{req.slot.base_branch}` ({req.slot.workdir})",
    ]
    if gate.focus.strip():
        sections.append(f"## Focus\n\n{gate.focus.strip()}")
    if prior_blocking:
        bullets = "\n".join(f"- `{f.location}`: {f.issue}" for f in prior_blocking)
        sections.append(
            "## Prior review findings\n\n"
            "A prior review in this session requested changes for these blocking issues. "
            f"Verify each is resolved in the current diff:\n\n{bullets}"
        )
    if req.description:
        sections.append(f"## Author's description\n\n{req.description}")
    body = await (_merge_sections(req, merge) if merge else _range_sections(req))
    return "\n\n".join(sections + body)


async def _range_sections(req: LandRequest) -> list[str]:
    span = f"{req.base_sha}..{req.candidate}"
    stat = await git_checked(req.slot.host_repo, "diff", "--stat", span)
    diff = await git_checked(
        req.slot.host_repo, "diff", span, "--", ".", *EXCLUDED_PATHSPECS,
    )
    return [
        f"Proposed squash message:\n\n```\n{req.message}\n```",
        f"## Changed files\n\n```\n{stat.strip()}\n```",
        _diff_section(diff, req, "git diff FETCH_HEAD^...FETCH_HEAD", excluded=True),
    ]


async def _merge_sections(req: LandRequest, merge: MergeInfo) -> list[str]:
    span = f"{req.base_sha}..{merge.parents[1]}"
    log = await git_checked(req.slot.host_repo, "log", "--oneline", "--no-decorate", span)
    commits = [ln for ln in log.splitlines() if ln.strip()]
    shown = commits[:MAX_LISTED_MERGE_COMMITS]
    if len(commits) > len(shown):
        shown.append(f"… and {len(commits) - len(shown)} more")
    sections = [
        f"Merge commit message:\n\n```\n{req.message}\n```",
        f"## Merged commits ({len(commits)} from `{merge.merged_from}`)\n\n```\n"
        + "\n".join(shown) + "\n```",
    ]
    if merge.clean:
        sections.append(
            f"## Conflict resolutions\n\n{clean_merge_summary(merge, len(commits))}. "
            "The merged commits were reviewed when they landed on "
            f"`{merge.merged_from}`; only the merge itself is under review. "
            "The full range diff, if you want it: "
            f"`git diff FETCH_HEAD^1 FETCH_HEAD` after `git fetch origin {req.candidate_ref}`."
        )
        return sections
    patch = await asyncio.to_thread(combined_patch, req.slot.host_repo, req.candidate)
    sections.append(
        "## Conflict resolutions\n\nCombined diff of the merge against both parents "
        f"(`{len(merge.conflict_paths)}` files):\n\n```\n"
        + "\n".join(merge.conflict_paths) + "\n```"
    )
    sections.append(_diff_section(patch, req, "git show --cc FETCH_HEAD"))
    return sections


def _diff_section(
    diff: str, req: LandRequest, command: str, *, excluded: bool = False,
) -> str:
    if diff.strip():
        note = f"{EXCLUDED_NOTE}\n\n" if excluded else ""
        return f"## Diff\n\n{note}```diff\n{diff}\n```"
    reason = (
        "Only lock/generated files changed, which are not inlined."
        if excluded
        else "Diff is empty."
    )
    return (
        f"## Diff\n\n{reason} Fetch the candidate and read it yourself "
        f"(narrow per file with `-- <path>`):\n\n```\ncd {req.slot.workdir} && "
        f"git fetch origin {req.candidate_ref} && {command}\n```"
    )
