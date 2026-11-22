from __future__ import annotations

from pathlib import Path

import pytest

from hypergolic.gates.candidate import CandidateError, derive_message, rebase_candidate
from tests.helpers.git import init_repo, run_git


def _commit(repo: Path, files: dict[str, str], message: str) -> str:
    for name, content in files.items():
        (repo / name).write_text(content)
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-m", message)
    return run_git(repo, "rev-parse", "HEAD").stdout.strip()


async def test_rebase_candidate_clean_merge_of_diverged_multi_commit_branch(tmp_path):
    repo = tmp_path / "repo"
    init_repo(repo)
    base = run_git(repo, "rev-parse", "HEAD").stdout.strip()

    run_git(repo, "checkout", "-b", "feat", base)
    _commit(repo, {"feat1.txt": "one\n"}, "add feat1")
    feat_tip = _commit(repo, {"feat2.txt": "two\n"}, "add feat2")

    run_git(repo, "checkout", "main")
    main_tip = _commit(repo, {"main.txt": "from main\n"}, "advance main")

    msg = await derive_message(repo, main_tip, feat_tip)
    assert msg == "add feat1\n\nadd feat2"

    rebased, reason = await rebase_candidate(
        repo, candidate=feat_tip, new_tip=main_tip, message=msg,
    )
    assert rebased is not None and reason == ""
    assert run_git(repo, "rev-parse", f"{rebased}^").stdout.strip() == main_tip
    assert run_git(repo, "show", f"{rebased}:main.txt").stdout == "from main\n"
    assert run_git(repo, "show", f"{rebased}:feat1.txt").stdout == "one\n"
    assert run_git(repo, "show", f"{rebased}:feat2.txt").stdout == "two\n"


async def test_rebase_candidate_conflict_lists_conflicted_paths(tmp_path):
    repo = tmp_path / "repo"
    init_repo(repo)
    base = _commit(repo, {"a.txt": "base\n", "b.txt": "base\n"}, "seed")

    run_git(repo, "checkout", "-b", "feat", base)
    feat_tip = _commit(repo, {"a.txt": "feat\n", "b.txt": "feat\n"}, "feat edit")

    run_git(repo, "checkout", "main")
    main_tip = _commit(repo, {"a.txt": "main\n", "b.txt": "main\n"}, "main edit")

    rebased, reason = await rebase_candidate(
        repo, candidate=feat_tip, new_tip=main_tip, message="feat edit",
    )
    assert rebased is None
    assert reason == "conflicts in a.txt, b.txt"


async def test_rebase_candidate_truncates_many_conflicted_paths(tmp_path):
    repo = tmp_path / "repo"
    init_repo(repo)
    files = {f"f{i}.txt": "base\n" for i in range(7)}
    base = _commit(repo, files, "seed")

    run_git(repo, "checkout", "-b", "feat", base)
    feat_tip = _commit(repo, {k: "feat\n" for k in files}, "feat edit")

    run_git(repo, "checkout", "main")
    main_tip = _commit(repo, {k: "main\n" for k in files}, "main edit")

    rebased, reason = await rebase_candidate(
        repo, candidate=feat_tip, new_tip=main_tip, message="feat edit",
    )
    assert rebased is None
    assert reason == "conflicts in f0.txt, f1.txt, f2.txt, f3.txt, f4.txt (+2 more)"


async def test_rebase_candidate_unrelated_histories_reports_reason(tmp_path):
    repo = tmp_path / "repo"
    init_repo(repo)
    main_tip = run_git(repo, "rev-parse", "HEAD").stdout.strip()

    run_git(repo, "checkout", "--orphan", "other")
    run_git(repo, "rm", "-rf", ".")
    other_tip = _commit(repo, {"other.txt": "hi\n"}, "orphan")

    rebased, reason = await rebase_candidate(
        repo, candidate=other_tip, new_tip=main_tip, message="orphan",
    )
    assert rebased is None
    assert "unrelated histories" in reason


async def test_rebase_candidate_rejects_already_applied_changes(tmp_path):
    repo = tmp_path / "repo"
    init_repo(repo)
    base = run_git(repo, "rev-parse", "HEAD").stdout.strip()

    run_git(repo, "checkout", "-b", "feat", base)
    feat_tip = _commit(repo, {"same.txt": "applied\n"}, "feat change")

    run_git(repo, "checkout", "main")
    main_tip = _commit(repo, {"same.txt": "applied\n"}, "squashed change")

    with pytest.raises(CandidateError, match="nothing to land"):
        await rebase_candidate(
            repo, candidate=feat_tip, new_tip=main_tip, message="feat change",
        )
