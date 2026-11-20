"""Host paths → where a sandboxed agent sees them."""

from __future__ import annotations

from pathlib import Path

from hypergolic.config.settings import HARNESS_DIR
from hypergolic.sandbox.model.constants import HARNESS_MOUNT, PACKAGE_MOUNT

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


def container_path(host_path: str | Path) -> str:
    """Where a sandboxed agent sees ``host_path``; the host path when unmounted."""
    for root, mount in ((HARNESS_DIR, HARNESS_MOUNT), (_PACKAGE_ROOT, PACKAGE_MOUNT)):
        rel = _relative(host_path, root)
        if rel is not None:
            return f"{mount}/{rel}"
    return str(Path(host_path).expanduser().resolve())


def harness_relative(host_path: str | Path) -> str | None:
    rel = _relative(host_path, HARNESS_DIR)
    return str(rel) if rel is not None else None


def is_builtin(host_path: str | Path | None) -> bool:
    return host_path is not None and _relative(host_path, _PACKAGE_ROOT) is not None


def language(path: str | Path) -> str:
    return _LANGUAGES.get(Path(path).suffix.lower(), "text")
