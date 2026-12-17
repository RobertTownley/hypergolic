from __future__ import annotations

import hashlib
import importlib
import importlib.machinery
import importlib.util
import inspect
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import TYPE_CHECKING, Any

from packaging.requirements import InvalidRequirement, Requirement
from pydantic import BaseModel, ConfigDict, ValidationError

import hypergolic.config.settings as config
from hypergolic.harness.project import Project

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App

_EXTENSION_PREFIX = "_hypergolic_extension_"
_PLUGIN_PREFIX = "_hypergolic_plugin_"
_KEEP_CHECKOUTS = 3
_session_workspace: dict[Path, Path] | tuple[Path, Path] | None = None


class ExtensionError(RuntimeError):
    pass


@dataclass(frozen=True, init=False)
class ExtensionContext[OptsT = Any]:
    repo: Path
    root: Path
    options: OptsT
    resolved_sha: str | None
    _app: App | None = field(repr=False, compare=False)

    def __init__(
        self,
        repo: Path,
        root: Path,
        options: Any = None,
        resolved_sha: str | None = None,
        _app: App | None = None,
    ) -> None:
        object.__setattr__(self, "repo", repo)
        object.__setattr__(self, "root", root)
        object.__setattr__(self, "options", options)
        object.__setattr__(self, "resolved_sha", resolved_sha)
        object.__setattr__(self, "_app", _app)

    def has_tool(self, tool_id: str) -> bool:
        if self._app is None:
            return False
        return any(t.id == tool_id for lst in self._app._tool_lists() for t in lst)

    def has_skill(self, skill_id: str) -> bool:
        if self._app is None:
            return False
        return self._app.get_skill(skill_id) is not None

    def has_mcp_server(self, server_id: str) -> bool:
        if self._app is None:
            return False
        return server_id in self._app._mcp_servers

    def has_watcher(self, watcher_id: str) -> bool:
        if self._app is None:
            return False
        return self._app.get_watcher(watcher_id) is not None


class Extension(BaseModel):
    project: Callable[..., Project]
    options: type[BaseModel] | None = None

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")


@dataclass(frozen=True, init=False)
class PluginContext[OptsT = Any]:
    app: App
    root: Path
    repo: Path | None
    options: OptsT
    resolved_sha: str | None

    def __init__(
        self,
        app: App,
        root: Path,
        repo: Path | None = None,
        options: Any = None,
        resolved_sha: str | None = None,
    ) -> None:
        object.__setattr__(self, "app", app)
        object.__setattr__(self, "root", root)
        object.__setattr__(self, "repo", repo)
        object.__setattr__(self, "options", options)
        object.__setattr__(self, "resolved_sha", resolved_sha)


class Plugin[OptsT = Any, ExportsT = Any](BaseModel):
    setup: Callable[[PluginContext[OptsT]], ExportsT]
    options: type[BaseModel] | None = None

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")


def load_extension(
    path: str | Path,
    ref: str | Sequence[str] | None = "main",
    options: dict[str, object] | None = None,
    *,
    app: App | None = None,
) -> Project:
    repo, subdir, target = _resolve_git_target(path)
    root, resolved_sha = _materialize_root(
        repo=repo,
        subdir=subdir,
        target=target,
        ref=ref,
        entry_filename="extension.py",
        cache_bucket="extensions",
        caller_hint="app.extend",
    )
    _check_dependencies(root, target)
    ext = _import_symbol(
        root=root,
        target=target,
        module_name="extension",
        attr_name="extension",
        expected_type=Extension,
        package_prefix=_EXTENSION_PREFIX,
    )
    parsed = _parse_options(
        ext.options,
        options or {},
        target=target,
        entry_filename="extension.py",
        caller_name="app.extend",
        reserved_names={"path", "ref", "on_error", "project_id"},
    )
    ctx = ExtensionContext(
        repo=repo,
        root=root,
        options=parsed,
        resolved_sha=resolved_sha,
        _app=app,
    )
    project = ext.project(ctx)
    if not isinstance(project, Project):
        raise ExtensionError(f"{target}/extension.py: project() must return a Project")
    if not _same_path(Path(project.git_root).expanduser().resolve(), repo):
        raise ExtensionError(f"{target}/extension.py: git_root must be ctx.repo ({repo})")
    project._extension_dir = "" if subdir == Path(".") else subdir.as_posix()
    project._extension_sha = resolved_sha
    return project


def load_plugin(
    app: App,
    plugin_or_path: Plugin[Any, Any] | str | Path,
    ref: str | Sequence[str] | None = "main",
    options: dict[str, object] | None = None,
) -> Any:
    if isinstance(plugin_or_path, Plugin):
        source_file = _callable_source_file(plugin_or_path.setup)
        root = source_file.parent if source_file is not None else config.HARNESS_DIR
        repo = _try_git_root(root)
        parsed = _parse_options(
            plugin_or_path.options,
            options or {},
            target=root,
            entry_filename=source_file.name if source_file is not None else "plugin.py",
            caller_name="app.use",
            reserved_names={"plugin_or_path", "path", "ref"},
        )
        ctx = PluginContext(app=app, root=root, repo=repo, options=parsed, resolved_sha=None)
        return plugin_or_path.setup(ctx)

    raw_target = Path(plugin_or_path).expanduser()
    if ref is None:
        raw = Path(os.path.abspath(raw_target))
        repo = _try_git_root(raw)
        if repo is not None:
            probe = _existing_ancestor(raw)
            subdir = _relative_to_repo(probe, raw.relative_to(probe), repo)
            target = repo / subdir
            override = _workspace_override(repo, subdir, "plugin.py")
            root = override if override is not None else target
        else:
            target = raw_target.resolve(strict=False)
            root = target
        if not (root / "plugin.py").is_file():
            raise ExtensionError(f"No plugin.py in {root}")
        resolved_sha = None
    else:
        repo, subdir, target = _resolve_git_target(plugin_or_path, "plugin.py")
        root, resolved_sha = _materialize_root(
            repo=repo,
            subdir=subdir,
            target=target,
            ref=ref,
            entry_filename="plugin.py",
            cache_bucket="plugins",
            caller_hint="app.use",
        )

    _check_dependencies(root, target)
    plugin_obj = _import_symbol(
        root=root,
        target=target,
        module_name="plugin",
        attr_name="plugin",
        expected_type=Plugin,
        package_prefix=_PLUGIN_PREFIX,
    )
    parsed = _parse_options(
        plugin_obj.options,
        options or {},
        target=target,
        entry_filename="plugin.py",
        caller_name="app.use",
        reserved_names={"plugin_or_path", "path", "ref"},
    )
    ctx = PluginContext(
        app=app,
        root=root,
        repo=repo,
        options=parsed,
        resolved_sha=resolved_sha,
    )
    return plugin_obj.setup(ctx)


def _callable_source_file(fn: Callable[..., Any]) -> Path | None:
    try:
        src = inspect.getsourcefile(fn)
    except TypeError:
        return None
    return Path(src).resolve() if src else None


def _parse_options(
    options_model: type[BaseModel] | None,
    options: dict[str, object],
    *,
    target: Path,
    entry_filename: str,
    caller_name: str,
    reserved_names: set[str],
) -> BaseModel | None:
    if options_model is None:
        if options:
            raise ExtensionError(
                f"{target}/{entry_filename} takes no options; got {', '.join(sorted(options))}"
            )
        return None
    known = {
        key
        for name, fld in options_model.model_fields.items()
        for key in (name, fld.alias)
        if key
    }
    reserved = sorted(known & reserved_names)
    if reserved:
        raise ExtensionError(
            f"{target}/{entry_filename}: options can't be named {', '.join(reserved)}"
        )
    unknown = sorted(set(options) - known)
    if unknown:
        raise ExtensionError(
            f"Unknown {caller_name} options for {target}: {', '.join(unknown)}; "
            f"expected {', '.join(sorted(known))}"
        )
    try:
        return options_model.model_validate(options)
    except ValidationError as exc:
        raise ExtensionError(f"Invalid {caller_name} options for {target}:\n{exc}") from exc


def use_session_workspace(repo: str, workspace: str) -> None:
    global _session_workspace
    repo_path = Path(repo).expanduser().resolve()
    ws_path = Path(workspace).expanduser().resolve()
    if isinstance(_session_workspace, dict):
        existing = {k: v for k, v in _session_workspace.items() if not _same_path(k, repo_path)}
        _session_workspace = {**existing, repo_path: ws_path}
    elif isinstance(_session_workspace, tuple):
        if _same_path(_session_workspace[0], repo_path):
            _session_workspace = {repo_path: ws_path}
        else:
            _session_workspace = {_session_workspace[0]: _session_workspace[1], repo_path: ws_path}
    else:
        _session_workspace = {repo_path: ws_path}


def clear_session_workspaces() -> None:
    global _session_workspace
    _session_workspace = None


def _same_path(a: Path, b: Path) -> bool:
    if a == b:
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _relative_to_repo(probe: Path, tail: Path, repo: Path) -> Path:
    resolved_probe = probe.resolve()
    target = resolved_probe / tail
    try:
        return target.relative_to(repo)
    except ValueError:
        pass
    for ancestor in (resolved_probe, *resolved_probe.parents):
        if _same_path(ancestor, repo):
            return resolved_probe.relative_to(ancestor) / tail
    raise ExtensionError(f"{target} is not inside git repository {repo}")


def _lookup_session_workspace(repo: Path) -> Path | None:
    if isinstance(_session_workspace, dict):
        if repo in _session_workspace:
            return _session_workspace[repo]
        for key, value in _session_workspace.items():
            if _same_path(key, repo):
                return value
        return None
    if isinstance(_session_workspace, tuple) and _same_path(_session_workspace[0], repo):
        return _session_workspace[1]
    return None


def _workspace_override(repo: Path, subdir: Path, entry_filename: str) -> Path | None:
    workspace = _lookup_session_workspace(repo)
    if workspace is None:
        return None
    root = workspace if subdir == Path(".") else workspace / subdir
    if not (root / entry_filename).is_file():
        rel = entry_filename if subdir == Path(".") else f"{subdir.as_posix()}/{entry_filename}"
        raise ExtensionError(f"No {rel} in session workspace {workspace}")
    return root


def _git(*args: str, cwd: Path) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise ExtensionError(f"git {' '.join(args)} failed in {cwd}: {result.stderr.strip()}")
    return result.stdout.strip()


def _existing_ancestor(target: Path) -> Path:
    probe = target
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    if not probe.exists():
        raise ExtensionError(f"Path does not exist: {target}")
    return probe if probe.is_dir() else probe.parent


def _try_git_root(path: Path) -> Path | None:
    try:
        probe = _existing_ancestor(path)
        return Path(_git("rev-parse", "--show-toplevel", cwd=probe)).resolve()
    except ExtensionError:
        return None


def _resolve_git_target(
    path: str | Path,
    entry_filename: str = "extension.py",
) -> tuple[Path, Path, Path]:
    raw = Path(os.path.abspath(Path(path).expanduser()))
    probe = _existing_ancestor(raw)
    try:
        repo = Path(_git("rev-parse", "--show-toplevel", cwd=probe)).resolve()
    except ExtensionError:
        if not (raw / entry_filename).is_file():
            raise ExtensionError(f"No {entry_filename} in {raw}") from None
        raise
    subdir = _relative_to_repo(probe, raw.relative_to(probe), repo)
    target = repo / subdir
    return repo, subdir, target


def _materialize_root(
    *,
    repo: Path,
    subdir: Path,
    target: Path,
    ref: str | Sequence[str] | None,
    entry_filename: str,
    cache_bucket: str,
    caller_hint: str,
) -> tuple[Path, str | None]:
    override = _workspace_override(repo, subdir, entry_filename)
    if override is not None:
        return override, None
    if ref is None:
        if not (target / entry_filename).is_file():
            raise ExtensionError(f"No {entry_filename} in {target}")
        return target, None
    return _checkout(
        repo=repo,
        subdir=subdir,
        ref=ref,
        entry_filename=entry_filename,
        cache_bucket=cache_bucket,
        caller_hint=caller_hint,
    )


def _resolve_ref_sha(
    repo: Path,
    ref: str | Sequence[str],
    caller_hint: str,
) -> tuple[str, str]:
    if isinstance(ref, str):
        candidates = (ref, "origin/main") if ref == "main" else (ref,)
    else:
        candidates = tuple(ref)
        if not candidates:
            raise ExtensionError(f"Empty ref sequence; pass {caller_hint}(..., ref=...)")

    for cand in candidates:
        try:
            return _git("rev-parse", "--verify", f"{cand}^{{commit}}", cwd=repo), cand
        except ExtensionError:
            continue

    raise ExtensionError(f"{repo} has no ref {ref!r}; pass {caller_hint}(..., ref=...)")


def _checkout(
    *,
    repo: Path,
    subdir: Path,
    ref: str | Sequence[str],
    entry_filename: str,
    cache_bucket: str,
    caller_hint: str,
) -> tuple[Path, str]:
    sha, matched_ref = _resolve_ref_sha(repo, ref, caller_hint)
    cache_key = hashlib.sha1(f"{repo}\0{subdir.as_posix()}".encode()).hexdigest()[:12]
    parent = config.INTERNALS_DIR / cache_bucket / cache_key
    dest = parent / sha
    checkout_root = dest if subdir == Path(".") else dest / subdir
    if not (checkout_root / entry_filename).is_file():
        shutil.rmtree(dest, ignore_errors=True)
        parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--quiet", "--shared", "--no-checkout", str(repo), str(dest), cwd=parent)
        if subdir != Path("."):
            _git("sparse-checkout", "set", "--no-cone", f"/{subdir.as_posix()}/", cwd=dest)
        _git("checkout", "--quiet", sha, cwd=dest)
        if not (checkout_root / entry_filename).is_file():
            rel = entry_filename if subdir == Path(".") else f"{subdir.as_posix()}/{entry_filename}"
            raise ExtensionError(f"{matched_ref} ({sha[:8]}) has no {rel} in {repo}")
    dest.touch()
    _prune(parent)
    return checkout_root, sha


def _prune(parent: Path) -> None:
    checkouts = sorted(parent.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in checkouts[_KEEP_CHECKOUTS:]:
        shutil.rmtree(stale, ignore_errors=True)


def _import_symbol[SymbolT](
    *,
    root: Path,
    target: Path,
    module_name: str,
    attr_name: str,
    expected_type: type[SymbolT],
    package_prefix: str,
) -> SymbolT:
    package = package_prefix + hashlib.sha1(str(target).encode()).hexdigest()[:12]
    for name in [n for n in sys.modules if n == package or n.startswith(package + ".")]:
        del sys.modules[name]
    importlib.invalidate_caches()
    spec = importlib.machinery.ModuleSpec(package, None, is_package=True)
    spec.submodule_search_locations = [str(root)]
    sys.modules[package] = importlib.util.module_from_spec(spec)
    try:
        module = importlib.import_module(f"{package}.{module_name}")
    except Exception as exc:
        raise ExtensionError(f"Failed to import {target}/{module_name}.py: {exc}") from exc
    obj = getattr(module, attr_name, None)
    if not isinstance(obj, expected_type):
        raise ExtensionError(
            f"{target}/{module_name}.py must define `{attr_name} = {expected_type.__name__}(...)`"
        )
    return obj


def _collect_group_requirements(
    groups: dict[str, object],
    group_name: str,
    target: Path,
    seen: set[str] | None = None,
) -> list[str]:
    visited = seen or set()
    if group_name in visited:
        return []
    visited.add(group_name)
    entries = groups.get(group_name)
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise ExtensionError(
            f"{target}/pyproject.toml: [dependency-groups].{group_name} must be a list"
        )
    collected: list[str] = []
    for entry in entries:
        if isinstance(entry, str):
            collected.append(entry)
        elif isinstance(entry, dict) and set(entry.keys()) == {"include-group"} and isinstance(
            entry["include-group"], str
        ):
            collected.extend(
                _collect_group_requirements(groups, entry["include-group"], target, visited)
            )
        else:
            raise ExtensionError(
                f"{target}/pyproject.toml: [dependency-groups].{group_name} entries must be strings "
                "or {include-group = '...'} tables"
            )
    return collected


def _declared_requirements(data: dict[str, object], target: Path) -> list[str]:
    declared: list[str] = []

    if "project" in data:
        project = data["project"]
        if not isinstance(project, dict):
            raise ExtensionError(f"{target}/pyproject.toml: [project] must be a table")
        deps = project.get("dependencies", [])
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise ExtensionError(
                f"{target}/pyproject.toml: [project].dependencies must be a list of strings"
            )
        declared.extend(deps)

    if "dependency-groups" in data:
        groups = data["dependency-groups"]
        if not isinstance(groups, dict):
            raise ExtensionError(f"{target}/pyproject.toml: [dependency-groups] must be a table")
        if "dev" in groups:
            declared.extend(_collect_group_requirements(groups, "dev", target))

    tool_section = data.get("tool")
    if isinstance(tool_section, dict) and "hypergolic" in tool_section:
        hg_tool = tool_section["hypergolic"]
        if not isinstance(hg_tool, dict):
            raise ExtensionError(f"{target}/pyproject.toml: [tool.hypergolic] must be a table")
        hg_deps = hg_tool.get("dependencies", [])
        if not isinstance(hg_deps, list) or not all(isinstance(d, str) for d in hg_deps):
            raise ExtensionError(
                f"{target}/pyproject.toml: [tool.hypergolic].dependencies must be a list of strings"
            )
        declared.extend(hg_deps)

    return list(dict.fromkeys(declared))


def _check_dependencies(root: Path, target: Path) -> None:
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return
    try:
        data = tomllib.loads(pyproject.read_text())
        declared = _declared_requirements(data, target)
        requirements = [Requirement(d) for d in declared]
    except (tomllib.TOMLDecodeError, InvalidRequirement) as exc:
        raise ExtensionError(f"{target}/pyproject.toml: {exc}") from exc
    unmet: dict[Requirement, str] = {}
    for req in requirements:
        if req.marker is not None and not req.marker.evaluate():
            continue
        try:
            installed = version(req.name)
        except PackageNotFoundError:
            unmet[req] = "not installed"
            continue
        if not req.specifier.contains(installed, prereleases=True):
            unmet[req] = f"installed {installed}"
    if unmet:
        details = ", ".join(f"{req} ({why})" for req, why in unmet.items())
        command = " ".join(shlex.quote(str(req)) for req in unmet)
        raise ExtensionError(f"{target} needs {details}. Run `uv add {command}` in {config.HARNESS_DIR}")
