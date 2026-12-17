from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

import hypergolic.config.settings as settings
import hypergolic.harness.validate as validate_mod
from hypergolic.gates.model import SandboxRepo, UserApproval, ValidateHarness
from hypergolic.gates.request import LandRequest
from hypergolic.gates.runner import run_pipeline
from hypergolic.gates.validate_harness import run_validate_harness
from hypergolic.git.sandbox_integrate import RepoSlot
from hypergolic.git.sandbox_repo import REPO_APP, REPO_HARNESS
from hypergolic.harness.project import Project
from hypergolic.schemas import Session

pytestmark = pytest.mark.timeout(10)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    return path


def _commit_all(path: Path, message: str = "commit") -> str:
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", message)
    return _git(path, "rev-parse", "HEAD")


def _session(project_root: Path) -> Session:
    return Session(
        id="sess-validate-test",
        model="sonnet",
        project_id="storefront",
        project_path=str(project_root),
        workspace_path=str(project_root),
        base_branch="main",
    )


def _request(
    *,
    host_repo: Path,
    candidate: str,
    repo: str,
    project: Project,
) -> LandRequest:
    slot = RepoSlot(
        repo=repo,
        host_repo=host_repo,
        workdir="/harness" if repo == REPO_HARNESS else "/app",
        base_branch="main",
        session_branch="main-sess",
        ref_scope=repo,
    )
    return LandRequest(
        session=_session(Path(project.git_root)),
        project=project,
        slot=slot,
        base_sha=candidate,
        candidate=candidate,
        candidate_ref="refs/heads/main",
        message="test",
        broadcast=AsyncMock(),
    )


_VALID_MAIN = """\
from hypergolic import App
from hypergolic.harness.app.state import set_app

app = App()
app.use_defaults()
set_app(app)
"""

_DUPLICATE_SKILL_MAIN = """\
from hypergolic import App, Skill
from hypergolic.harness.app.state import set_app

app = App()
app.register_skills([
    Skill(id="roadmap-alpha", name="A", description="a", prompt="a"),
    Skill(id="roadmap-alpha", name="B", description="b", prompt="b"),
])
set_app(app)
"""


@pytest.fixture(autouse=True)
def _skip_ty(monkeypatch):
    monkeypatch.setattr(validate_mod.shutil, "which", lambda _name: None)


async def test_valid_harness_candidate_passes(tmp_path):
    harness_repo = _init_repo(tmp_path / "harness")
    (harness_repo / "pyproject.toml").write_text('[project]\nname = "h"\nversion = "0.1.0"\n')
    (harness_repo / "main.py").write_text(_VALID_MAIN)
    sha = _commit_all(harness_repo)

    project = Project(id="storefront", name="S", description="d", git_root=str(tmp_path))
    verdict = await run_validate_harness(
        _request(host_repo=harness_repo, candidate=sha, repo=REPO_HARNESS, project=project),
    )
    assert verdict.ok
    assert verdict.lines[0].startswith("✓ validate harness")


async def test_duplicate_skill_in_harness_candidate_is_rejected(tmp_path):
    harness_repo = _init_repo(tmp_path / "harness")
    (harness_repo / "pyproject.toml").write_text('[project]\nname = "h"\nversion = "0.1.0"\n')
    (harness_repo / "main.py").write_text(_DUPLICATE_SKILL_MAIN)
    sha = _commit_all(harness_repo)

    project = Project(id="storefront", name="S", description="d", git_root=str(tmp_path))
    verdict = await run_validate_harness(
        _request(host_repo=harness_repo, candidate=sha, repo=REPO_HARNESS, project=project),
    )
    assert not verdict.ok
    assert verdict.lines[0] == "✗ validate harness"
    assert "Duplicate skill ID: 'roadmap-alpha'" in "\n".join(verdict.lines)


async def test_syntax_error_in_harness_candidate_is_rejected(tmp_path):
    harness_repo = _init_repo(tmp_path / "harness")
    (harness_repo / "pyproject.toml").write_text('[project]\nname = "h"\nversion = "0.1.0"\n')
    (harness_repo / "main.py").write_text("def broken(:\n")
    sha = _commit_all(harness_repo)

    project = Project(id="storefront", name="S", description="d", git_root=str(tmp_path))
    verdict = await run_validate_harness(
        _request(host_repo=harness_repo, candidate=sha, repo=REPO_HARNESS, project=project),
    )
    assert not verdict.ok
    assert "syntax error" in "\n".join(verdict.lines)


async def test_extension_candidate_validates_against_host_harness(tmp_path, monkeypatch):
    ext_repo = _init_repo(tmp_path / "storefront")
    ext_dir = ext_repo / "harness"
    ext_dir.mkdir()
    (ext_dir / "__init__.py").write_text("")
    (ext_dir / "extension.py").write_text(
        "from hypergolic import Extension, Project, Skill\n"
        "def build(ctx):\n"
        "    p = Project(id='storefront', name='S', description='d', git_root=str(ctx.repo))\n"
        "    p.register_skill(Skill(id='ext-skill', name='E', description='e', prompt='e'))\n"
        "    return p\n"
        "extension = Extension(project=build)\n"
    )
    good_sha = _commit_all(ext_repo, "valid extension")

    # Host harness registers a personal skill on the same project.
    host_harness = tmp_path / "host_harness"
    host_harness.mkdir()
    (host_harness / "pyproject.toml").write_text('[project]\nname = "h"\nversion = "0.1.0"\n')
    (host_harness / "main.py").write_text(
        "from hypergolic import App, Skill\n"
        "from hypergolic.harness.app.state import set_app\n"
        "app = App()\n"
        "app.use_defaults()\n"
        f"p = app.extend({str(ext_dir)!r})\n"
        "p.register_skill(Skill(id='personal-skill', name='P', description='p', prompt='p'))\n"
        "set_app(app)\n"
    )
    monkeypatch.setattr(settings, "HARNESS_DIR", host_harness)

    project = Project(id="storefront", name="S", description="d", git_root=str(ext_repo))
    project._extension_dir = "harness"

    ok_verdict = await run_validate_harness(
        _request(host_repo=ext_repo, candidate=good_sha, repo=REPO_APP, project=project),
    )
    assert ok_verdict.ok

    # Now commit a candidate where the extension introduces a colliding skill ID.
    (ext_dir / "extension.py").write_text(
        "from hypergolic import Extension, Project, Skill\n"
        "def build(ctx):\n"
        "    p = Project(id='storefront', name='S', description='d', git_root=str(ctx.repo))\n"
        "    p.register_skill(Skill(id='personal-skill', name='E', description='e', prompt='e'))\n"
        "    return p\n"
        "extension = Extension(project=build)\n"
    )
    bad_sha = _commit_all(ext_repo, "colliding skill")

    bad_verdict = await run_validate_harness(
        _request(host_repo=ext_repo, candidate=bad_sha, repo=REPO_APP, project=project),
    )
    assert not bad_verdict.ok
    assert "Duplicate skill ID: 'personal-skill'" in "\n".join(bad_verdict.lines)


async def test_pipeline_short_circuits_before_user_approval_on_invalid_harness(tmp_path):
    harness_repo = _init_repo(tmp_path / "harness")
    (harness_repo / "pyproject.toml").write_text('[project]\nname = "h"\nversion = "0.1.0"\n')
    (harness_repo / "main.py").write_text(_DUPLICATE_SKILL_MAIN)
    sha = _commit_all(harness_repo)

    project = Project(id="storefront", name="S", description="d", git_root=str(tmp_path))
    req = _request(host_repo=harness_repo, candidate=sha, repo=REPO_HARNESS, project=project)

    with patch("hypergolic.gates.runner.run_user_approval", new_callable=AsyncMock) as approval:
        verdict = await run_pipeline(
            [ValidateHarness(repo=SandboxRepo.HARNESS), UserApproval(repo=SandboxRepo.HARNESS)],
            req,
        )
    assert not verdict.ok
    approval.assert_not_awaited()
