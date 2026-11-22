from hypergolic.tools.shell_shaping import shape_shell_text


def test_strips_ansi_escape_sequences():
    raw = "\x1b[1m\x1b[32m58 passed\x1b[39m\x1b[22m\n"
    assert shape_shell_text(raw) == "58 passed\n"


def test_strips_git_status_hints():
    raw = (
        "On branch main\n"
        "Changes not staged for commit:\n"
        '  (use "git add <file>..." to update what will be committed)\n'
        '  (use "git restore <file>..." to discard changes in working directory)\n'
        "\tmodified:   foo.py\n"
    )
    shaped = shape_shell_text(raw)
    assert 'use "git ' not in shaped
    assert "modified:   foo.py" in shaped


def test_collapses_large_lockfile_diff_and_keeps_code_diff():
    lock_body = "\n".join(
        ["--- a/uv.lock", "+++ b/uv.lock", "@@ -1,15 +1,15 @@"]
        + [f"-old{i}" for i in range(12)]
        + [f"+new{i}" for i in range(15)]
    )
    raw = (
        f"diff --git a/uv.lock b/uv.lock\n{lock_body}\n"
        "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n+x = 1\n"
    )
    shaped = shape_shell_text(raw)
    assert "[uv.lock: +15 -12 lines omitted]" in shaped
    assert "diff --git a/app.py b/app.py" in shaped
    assert "+x = 1" in shaped


def test_keeps_small_lockfile_diff():
    raw = "diff --git a/uv.lock b/uv.lock\n--- a/uv.lock\n+++ b/uv.lock\n-a\n+b\n"
    assert shape_shell_text(raw) == raw


def test_trims_passing_pytest_to_summary():
    raw = (
        "============================= test session starts ==============================\n"
        "platform linux -- Python 3.14.2, pytest-9.0.0\n"
        "rootdir: /app\n"
        "configfile: pyproject.toml\n"
        "plugins: xdist-3.8.0\n"
        "collected 42 items\n"
        "\n"
        "..........................................                               [100%]\n"
        "============================== 42 passed in 0.85s ==============================\n"
    )
    assert shape_shell_text(raw) == "============================== 42 passed in 0.85s =============================="


def test_preserves_failing_pytest_details():
    raw = (
        "============================= test session starts ==============================\n"
        "platform linux -- Python 3.14.2\n"
        "rootdir: /app\n"
        "=== FAILURES ===\n"
        "E   AssertionError: 1 == 2\n"
        "========================= 1 failed, 41 passed in 0.9s ==========================\n"
    )
    shaped = shape_shell_text(raw)
    assert "platform linux" not in shaped
    assert "AssertionError: 1 == 2" in shaped
    assert "1 failed, 41 passed" in shaped


def test_trims_passing_vitest_and_keeps_failing_vitest():
    passing = (
        " RUN  v5.0.5 /app/ui\n"
        " \u2713 src/a.test.ts (10 tests) 12ms\n"
        " \u2713 src/b.test.ts (5 tests) 8ms\n"
        " Test Files  2 passed (2)\n"
        "      Tests  15 passed (15)\n"
    )
    shaped = shape_shell_text(passing)
    assert "src/a.test.ts" not in shaped
    assert "Test Files  2 passed (2)" in shaped

    failing = (
        " RUN  v5.0.5 /app/ui\n"
        " \u2713 src/a.test.ts (10 tests) 12ms\n"
        " FAIL  src/b.test.ts\n"
        " Test Files  1 failed | 1 passed (2)\n"
    )
    assert shape_shell_text(failing) == failing


def test_dedupes_repeated_warnings():
    w = "DeprecationWarning: legacy API will be removed"
    raw = f"start\n{w}\nmid\n{w}\n{w}\nend\n"
    assert shape_shell_text(raw) == f"start\n[x3] {w}\nmid\nend\n"
