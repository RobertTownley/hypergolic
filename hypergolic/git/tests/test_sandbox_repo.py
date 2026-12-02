

from hypergolic.git.sandbox_repo import (
    UPSTREAM_REFSPECS,
    clone_script,
    container_name,
    heal_script,
    hypergolic_ref,
    repo_opens,
    session_gitdir,
)


def test_paths():
    assert session_gitdir("app") == "/var/git/app.git"
    assert hypergolic_ref("acme", "main-ABC") == "refs/hypergolic/acme/main-ABC"
    assert container_name("hg-s1-cmd", "dev") == "hg-s1-cmd-dev-1"


def _script(**kw):
    return clone_script(
        repo="app", workdir="/app", src="/host/repo/.git",
        base_ref="refs/heads/main", branch="main",
        push_url="/quarantine/app.git", **kw,
    )


def test_clone_script_clones_shared_split_urls_when_missing():
    s = _script()
    assert f"if {repo_opens('/app')}; then" in s
    assert "elif [ -e /app/.git ]; then" in s
    assert "--shared" in s
    assert "--separate-git-dir=/var/git/app.git" in s
    assert "/host/repo/.git /app" in s
    assert "fetch --quiet origin refs/heads/main" in s
    assert "checkout --quiet -B main FETCH_HEAD" in s
    assert "remote set-url --push origin /quarantine/app.git" in s
    assert "config branch.main.merge refs/heads/main" in s
    assert "hooks" not in s


def test_heal_script_noops_without_clone_and_never_clones():
    s = heal_script(workdir="/app", src="/h/.git", push_url="/q/app.git")
    assert "[ -e /app/.git ] || exit 0" in s
    assert "clone" not in s


def test_clone_script_installs_pre_commit_hook():
    s = _script(pre_commit="uv run pytest -q")
    assert "/var/git/app.git/hooks/pre-commit" in s
    assert "uv run pytest -q" in s


def test_top_level_clone_keeps_default_tracking():
    assert "config --add remote.origin.fetch" not in _script()


def test_clone_and_heal_expose_github_refs_as_upstream():
    upstream, pr = UPSTREAM_REFSPECS
    wants = [
        f"config --replace-all remote.origin.fetch '{upstream}' :refs/remotes/upstream/",
        f"config --replace-all remote.origin.fetch '{pr}' :refs/remotes/pr/",
    ]
    for s in (_script(), heal_script(workdir="/app", src="/h/.git", push_url="/q/app.git")):
        for want in wants:
            assert want in s
            assert s.index(want) < s.rindex("fetch --quiet origin")


def test_child_clone_tracks_its_parent_checkpoint_as_origin_branch():
    s = clone_script(
        repo="app", workdir="/app", src="/host/repo/.git",
        base_ref="refs/hypergolic/p/main-P1", branch="main",
        push_url="/quarantine/app.git",
    )
    assert "config --add remote.origin.fetch '+refs/heads/*:refs/remotes/origin/*'" in s
    assert "config --add remote.origin.fetch '^refs/heads/main'" in s
    assert "config --add remote.origin.fetch +refs/hypergolic/p/main-P1:refs/remotes/origin/main" in s
    assert s.index("^refs/heads/main") < s.rindex("fetch --quiet origin")


def test_clone_script_pin_checks_out_sha_instead_of_fetch_head():
    s = _script(pin="c" * 40)
    assert f"checkout --quiet -B main {'c' * 40}" in s
    assert "checkout --quiet -B main FETCH_HEAD" not in s
    assert "fetch --quiet origin refs/heads/main" in s
