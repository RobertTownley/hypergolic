from __future__ import annotations

import ast
import asyncio
import shutil
import sys
from pathlib import Path

_PACKAGE_SOURCE_ROOT = Path(__file__).resolve().parents[2]


def _check_filesystem(root: Path) -> tuple[list[str], int]:
    """Check harness filesystem health. Returns (issues, checks_passed)."""
    issues: list[str] = []
    checks_passed = 0

    main_py = root / "main.py"
    if not main_py.exists():
        issues.append(f"main.py not found at {main_py}")
    else:
        checks_passed += 1
        try:
            ast.parse(main_py.read_text())
            checks_passed += 1
        except SyntaxError as e:
            issues.append(f"main.py syntax error: {e}")

    pyproject = root / "pyproject.toml"
    if not pyproject.exists():
        issues.append("pyproject.toml not found")
    else:
        checks_passed += 1

    return issues, checks_passed


async def _run_subprocess(
    args: list[str],
    cwd: str,
    timeout_seconds: int,
    error_label: str,
    use_stdout: bool = False,
) -> tuple[list[str], int, str]:
    issues: list[str] = []
    checks_passed = 0
    stdout_text = ""
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        async with asyncio.timeout(timeout_seconds):
            stdout_bytes, stderr_bytes = await proc.communicate()
        stdout_text = stdout_bytes.decode(errors="replace").strip()
        if proc.returncode != 0:
            output = stdout_text if use_stdout else stderr_bytes.decode(errors="replace").strip()
            lines = output.splitlines()
            if len(lines) > 20:
                output = "\n".join(lines[-20:])
            issues.append(f"{error_label}:\n{output}")
        else:
            checks_passed += 1
    except TimeoutError:
        issues.append(f"{error_label} timed out (>{timeout_seconds}s)")
    except Exception as e:
        issues.append(f"{error_label} error: {e}")
    return issues, checks_passed, stdout_text


def _build_validate_snippet(root: Path, project_path: str, workspace_path: str) -> str:
    return f"""
import sys
from pathlib import Path
sys.path.insert(0, {str(root)!r})
from hypergolic.harness.extension import use_session_workspace
if {project_path!r} and {workspace_path!r}:
    use_session_workspace({project_path!r}, {workspace_path!r})
import main
from hypergolic.harness.app.state import get_app
from hypergolic.harness.app.validation import validate_app
try:
    app = get_app()
except RuntimeError:
    print("ERROR: main.py did not call set_app()", file=sys.stderr)
    sys.exit(1)
errors = validate_app(app)
if errors:
    for e in errors:
        print(e, file=sys.stderr)
    sys.exit(1)
if {project_path!r} and {workspace_path!r}:
    import os
    proj_resolved = Path({project_path!r}).expanduser().resolve()
    ws_resolved = Path({workspace_path!r}).expanduser().resolve()
    for p in app.projects:
        if p.extension_dir is None:
            continue
        p_root = Path(p.git_root).expanduser().resolve()
        same = p_root == proj_resolved
        if not same:
            try:
                same = os.path.samefile(p_root, proj_resolved)
            except OSError:
                same = False
        if same:
            ext_dir = ws_resolved / p.extension_dir if p.extension_dir else ws_resolved
            print(f"EXT_WORKSPACE={{ext_dir}}")
            break
"""


def _extract_extension_workspace(stdout_text: str) -> Path | None:
    for line in stdout_text.splitlines():
        if line.startswith("EXT_WORKSPACE="):
            candidate = Path(line.removeprefix("EXT_WORKSPACE=").strip())
            if candidate.is_dir():
                return candidate
    return None


async def _check_import_and_config(
    root: Path,
    project_path: str,
    workspace_path: str,
) -> tuple[list[str], int, Path | None]:
    """Import main.py and validate_app() in a subprocess against the given harness files."""
    issues, passed, stdout_text = await _run_subprocess(
        args=[sys.executable, "-c", _build_validate_snippet(root, project_path, workspace_path)],
        cwd=str(root),
        timeout_seconds=20,
        error_label="main.py import/config failed",
    )
    ext_workspace = _extract_extension_workspace(stdout_text) if not issues else None
    return issues, passed, ext_workspace


async def _check_types(root: Path) -> tuple[list[str], int]:
    """Run ty check over the harness directory."""
    if not shutil.which("ty"):
        return [], 0
    issues, passed, _ = await _run_subprocess(
        args=["ty", "check", str(root)],
        cwd=str(root),
        timeout_seconds=30,
        error_label="Type errors",
        use_stdout=True,
    )
    return issues, passed


async def _check_extension_types(harness_root: Path, ext_root: Path) -> tuple[list[str], int]:
    """Run ty check over the workspace extension directory using the harness interpreter."""
    if not shutil.which("ty"):
        return [], 0
    args = [
        "ty",
        "check",
        "--python",
        sys.executable,
        "--extra-search-path",
        str(_PACKAGE_SOURCE_ROOT),
        str(ext_root),
    ]
    issues, passed, _ = await _run_subprocess(
        args=args,
        cwd=str(harness_root),
        timeout_seconds=30,
        error_label=f"Extension type errors ({ext_root})",
        use_stdout=True,
    )
    return issues, passed


async def validate_harness_dir(
    root: Path,
    *,
    project_path: str = "",
    workspace_path: str = "",
) -> tuple[list[str], int]:
    """Validate a harness directory (and optional project extension workspace).

    Returns ``(issues, checks_passed)``.
    """
    issues: list[str] = []
    checks_passed = 0

    fs_issues, fs_passed = _check_filesystem(root)
    issues.extend(fs_issues)
    checks_passed += fs_passed

    has_valid_syntax = (root / "main.py").exists() and not any(
        "main.py" in i for i in issues
    )
    if has_valid_syntax:
        import_issues, import_passed, ext_workspace = await _check_import_and_config(
            root, project_path, workspace_path
        )
        issues.extend(import_issues)
        checks_passed += import_passed

        type_issues, type_passed = await _check_types(root)
        issues.extend(type_issues)
        checks_passed += type_passed

        if ext_workspace is not None:
            ext_issues, ext_passed = await _check_extension_types(root, ext_workspace)
            issues.extend(ext_issues)
            checks_passed += ext_passed

    return issues, checks_passed
