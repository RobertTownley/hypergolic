Configure a **project sandbox** — the containerized environment the agent runs every shell command in. A destructive command is contained to a disposable environment, not the host.

## The model
Signatures are in `/hypergolic/sandbox/model/` (`ProjectSandbox`, `Container`, `Image`, `Port`, `Healthcheck`, `Volume`, `Network`, `Egress`, `HostMount`). Read them before authoring.

Attach a sandbox with `project.configure_sandbox(sandbox)`, replace one with `project.replace_sandbox(sandbox)`, or layer personal adjustments onto a shared sandbox with `project.modify_sandbox(fn)` (`sb.allow_egress(...)`, `sb.get_container("dev").add_host_mount(..., optional=True)`, `.set_env(...)`). Set `HostMount(..., optional=True)` for machine-specific directories so missing host paths are skipped cleanly.

## Semantics
- **Three states**:
  - No `configure_sandbox` call: built-in Ubuntu dev container with `Egress.DenyAll()`.
  - `configure_sandbox(sandbox)`: used exactly as written.
  - `configure_sandbox(None)`: no `cmd` tool at all (non-coding projects).
- **Egress is default-deny** unless the project grants it: `DenyAll()`, `Allow([hosts])` (domain-level, via proxy), or `AllowAll()`. Containers always reach each other by service name.
- **No default container**: with multiple containers, `cmd` requires a `container` argument.
- **Built-in mounts in every container**:
  - `/app` session workspace rw (one shared tree; gitdir in a session volume at `/var/git`)
  - `/harness` per-session harness clone rw
  - `/tools` command interface ro
  - `/hypergolic` Hypergolic source ro
  - `/host-repos` host repos ro
  - Other host dirs need `HostMount` (read-only by default; opt into writes explicitly).
- **`command_timeout`** overrides the 120s `cmd` default. Raise it when slow pre-commit hooks make agents background commits.
- **Resource limits**: `cpus=` / `mem_limit=` per container; unset means the whole host.
  - `nproc` ignores the CPU quota, so read `HG_CPUS` for worker counts.
  - Idle JVMs are the usual memory cost, so pair `mem_limit` with `-Xmx`.
- **Dynamic ports**: `expose=[Port(...)]` allocates a free host port per session, surfaced in session context. Never hardcode a host port.
- **Custom tools that run in the sandbox**: call `hypergolic.run_in_project_sandbox(ctx, sandbox, command, container=...)`. It uses the same containers as `cmd`, starting them if needed. Don't import `hypergolic.sandbox.*` internals.
- Append `*BROWSER_STEPS` from `hypergolic.sandbox.model` to a Debian Python 3 container's `Image.steps` to bake pinned Playwright (`PLAYWRIGHT_VERSION`), headless Chromium, and `/usr/local/bin/hg-browser`
- Wrap `make_browser_tool(...)` from `hypergolic.contrib.tools.browser` to expose a project-specific screenshot or UI-inspection command
- Return visual assets from custom tools with `ToolResult.image` / `ToolResult.image_file` or `CommandResult.image` / `CommandResult.image_file`

## Advising the user
- **No external Dockerfiles**: `Container.image` is a registry ref or `Image(steps=[...])` of verbatim instructions. Registry refs are pull-only for `skip_workspace_mount` infra; workspace containers build FROM them. To reuse a Dockerfile, read its body into `steps`.
- Dev images should carry the tooling agents need (git, node, etc). Only uv/git/jq/ast-grep/`edit` (hypergolic/sandbox/edit.py) are injected at compile.
- The /app mount gives hot reloading when the dev server watches it.
- Run per-session dependencies (databases, caches) as sibling containers, with env vars that point at them.
- Builds need egress: add package registries to `Egress.Allow` or installs hang.
- Build caching:
  - Prefer a prebuilt image plus the /app bind mount.
  - Put dependency installs before `COPY .`.
  - Use BuildKit cache mounts for uv/pip/npm and apt indexes.
  - Lift toolchains from official images (`COPY --from=node:...`) instead of adding third-party apt repos.
