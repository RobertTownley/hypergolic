"""Host paths → where a sandboxed agent sees them."""

from __future__ import annotations

from pathlib import Path

import hypergolic.config.settings as config
from hypergolic.sandbox.model.constants import (
    HARNESS_MOUNT,
    PACKAGE_MOUNT,
    WORKSPACE_MOUNT,
)

_PACKAGE_ROOT = Path(__file__).resolve().parent.parent.parent

_LANGUAGES = {
    ".md": "markdown",
    ".py": "python",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".json": "json",
    ".txt": "text",
}


def _relative(host_path: str | Path, root: Path) -> Path | None:
    try:
        return Path(host_path).expanduser().resolve().relative_to(root.resolve())
    except ValueError:
        return None


def _extension_workspace_path(host_path: Path) -> str | None:
    for bucket in ("extensions", "plugins"):
        rel_cache = _relative(host_path, config.INTERNALS_DIR / bucket)
        if rel_cache is not None and len(rel_cache.parts) >= 3:
            in_repo = Path(*rel_cache.parts[2:])
            return f"{WORKSPACE_MOUNT}/{in_repo.as_posix()}"

    from hypergolic.harness.app.state import get_app

    try:
        app = get_app()
    except RuntimeError:
        return None

    for project in app.projects:
        if project.extension_dir is None:
            continue
        repo_root = Path(project.git_root).expanduser()
        ext_root = repo_root / project.extension_dir if project.extension_dir else repo_root
        if _relative(host_path, ext_root) is not None:
            rel_repo = _relative(host_path, repo_root)
            if rel_repo is not None:
                return f"{WORKSPACE_MOUNT}/{rel_repo.as_posix()}"
    return None


def container_path(host_path: str | Path) -> str:
    """Where a sandboxed agent sees ``host_path``; the host path when unmounted."""
    expanded = Path(host_path).expanduser()
    for root, mount in ((config.HARNESS_DIR, HARNESS_MOUNT), (_PACKAGE_ROOT, PACKAGE_MOUNT)):
        rel = _relative(expanded, root)
        if rel is not None:
            return f"{mount}/{rel}"
    ext_path = _extension_workspace_path(expanded)
    if ext_path is not None:
        return ext_path
    return str(expanded.resolve())


def harness_relative(host_path: str | Path) -> str | None:
    rel = _relative(host_path, config.HARNESS_DIR)
    return str(rel) if rel is not None else None


def is_builtin(host_path: str | Path | None) -> bool:
    return host_path is not None and _relative(host_path, _PACKAGE_ROOT) is not None


def language(path: str | Path) -> str:
    return _LANGUAGES.get(Path(path).suffix.lower(), "text")
