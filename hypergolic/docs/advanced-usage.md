# Advanced Usage

## Custom Tools

Custom tools are Python functions with typed inputs, structured outputs, and approval policies. A tool's availability depends on where you register it:

| Registered on    | Available when                  |
| ---------------- | ------------------------------- |
| `app`            | All sessions, always            |
| `project`        | Only in that project's sessions |
| `skill`          | Only when that skill is active  |
| `role`           | Only when that role is active   |
| `workflow_state` | Only during that workflow state |

### Defining Tools

A tool needs four things: an ID, a description (so the agent knows when to use it), an input schema, and a run function.

```python
from hypergolic import Tool, InputSchema, ToolResult, ToolContext

class ValidateInput(InputSchema):
    fix: bool = False

async def run_validate(inp: ValidateInput, ctx: ToolContext) -> ToolResult:
    import subprocess
    cmd = ["./bin/validate"]
    if inp.fix:
        cmd.append("--fix")
    # `working_directory()` is the session's workspace. Always use this for
    # subprocesses that touch project files — hardcoding a path will point
    # at the wrong checkout.
    cwd = str(ctx.session.working_directory())
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return ToolResult(
        content=[{"type": "text", "text": result.stdout + result.stderr}],
        is_error=result.returncode != 0,
    )

validate_tool = Tool(
    id="validate",
    name="Validate",
    description="Run the project's validation suite. Use --fix to auto-fix issues.",
    input_schema=ValidateInput,
    run=run_validate,
    approval="ALLOW",
)
```

### Returning Visual Assets and Browser Tools

Custom tools can return images directly without printing base64 to stdout. Hypergolic resizes and re-encodes images within provider limits and attaches them to the calling tool result:

```python
from hypergolic import CommandResult, ToolResult

# From a host tool:
return ToolResult.image_file("/tmp/chart.png", text="Generated chart")
return CommandResult.image(png_bytes, "image/png", stdout="rendered\n")
```

To drive and screenshot web UIs inside a sandbox, append `*BROWSER_STEPS` from `hypergolic.sandbox.model` to your container's `Image.steps` and build a project-specific capture tool with `make_browser_tool`:

```python
from hypergolic.contrib.tools.browser import BrowserScene, make_browser_tool
from hypergolic.sandbox.model import BROWSER_STEPS, Container, Image, ProjectSandbox

sandbox = ProjectSandbox(
    id="web-sandbox",
    containers=[Container(id="dev", image=Image(base="python:3.14-bookworm", steps=[*BROWSER_STEPS]))],
)

preview_tool = make_browser_tool(
    id="preview_ui",
    name="Preview UI",
    description="Render and screenshot the sandbox UI offline against fixtures",
    sandbox=sandbox,
    static_dir="/app/dist",
    fixture="/app/assets/screenshots.json",
    scenes={"home": BrowserScene(steps=[{"wait": 500}, {"shot": "home"}])},
)
```

### Session working directory

Tools that run subprocesses or touch the filesystem should use
`ctx.session.working_directory()` to find the correct cwd:

- In a normal session it returns the project's `git_root`.
- In a dispatched session with a workspace it returns the workspace path.

This lets a single tool definition work correctly whether the agent is
editing the main checkout or an isolated workspace. Hardcoding the project
path causes tests/lint/build commands to silently run against the wrong
checkout — newly written files appear missing, and edits aren't reflected.

Register it globally or on a specific project:

```python
# Available in all sessions
app.register_tool(validate_tool)

# Available only in this project
project.register_tool(validate_tool)
```

### Approval Policies

The `approval` field controls whether the user is prompted before the tool runs. It can be a string shortcut or a callable:

```python
from hypergolic import ToolApprovalDecision, ApprovalContext

# String shortcuts
tool = Tool(..., approval="ALLOW")              # Never ask
tool = Tool(..., approval="REQUIRE_APPROVAL")   # Always ask
tool = Tool(..., approval="DENY")               # Never run

# Dynamic approval based on input
def deploy_approval(ctx: ApprovalContext):
    if ctx.input.environment == "production":
        return ToolApprovalDecision(
            decision="REQUIRE_APPROVAL",
            context="Deploying to production",
        )
    return ToolApprovalDecision(decision="ALLOW")

tool = Tool(..., approval=deploy_approval)
```

### Tool Parameters

Define parameters as fields on your `InputSchema` subclass. Pydantic handles validation and type coercion:

```python
class DeployInput(InputSchema):
    environment: str = "staging"
    dry_run: bool = False
    timeout: int = 300
```

The schema is automatically converted to JSON Schema for the LLM.

### Skill-Gated Tools

Tools registered on a skill are only available when that skill is active:

```python
semgrep_tool = Tool(
    id="semgrep",
    name="Semgrep",
    description="Run semgrep security scan on the codebase",
    input_schema=SemgrepInput,
    run=run_semgrep,
)

security_skill = Skill(
    id="security-reviewer",
    name="Security Review",
    description="Review code for security vulnerabilities",
    prompt_path="~/.hypergolic/prompts/skills/security-reviewer.md",
    tools=[semgrep_tool],
)
app.register_skill(security_skill)
```

## Watchers

Watchers poll external systems on the host (such as GitHub PR reviews, CI checks, or deploy pipelines) and deliver structured events to the session that started the work—without requiring inbound webhooks.

### Defining a Watcher

A `Watcher` declares typed parameters, optional cursor state, a polling interval, an explicit `delivery` policy, and an async `poll` function:

```python
from datetime import timedelta
from pydantic import BaseModel, Field

from hypergolic import PollResult, WatchContext, WatchEvent, Watcher


class PrWatchParams(BaseModel):
    pr_number: int


class PrWatchState(BaseModel):
    seen_ids: list[int] = Field(default_factory=list)


async def poll_pr(
    params: PrWatchParams,
    state: PrWatchState | None,
    ctx: WatchContext,
) -> PollResult:
    cursor = state or PrWatchState()
    comments, pr_state = await fetch_pr_comments(ctx.project_path, params.pr_number)
    new_comments = [c for c in comments if c["id"] not in cursor.seen_ids]
    next_state = PrWatchState(seen_ids=[*cursor.seen_ids, *(c["id"] for c in new_comments)])

    events = [
        WatchEvent(
            kind="review_comment",
            title=f"Review comment on PR #{params.pr_number}",
            body=c["body"],
            data={"comment_id": c["id"], "path": c.get("path")},
        )
        for c in new_comments
    ]
    if pr_state in {"MERGED", "CLOSED"}:
        return PollResult.complete(*events, state=next_state)
    if events:
        return PollResult.emit(*events, state=next_state)
    return PollResult.noop(state=next_state)


pr_watcher = Watcher(
    id="pr-reviews",
    name="PR Reviews",
    description="Poll a GitHub PR for new review feedback",
    params_schema=PrWatchParams,
    state_schema=PrWatchState,
    interval=timedelta(seconds=60),
    delivery="wake",
    max_auto_turns=3,
    prompt="Inspect the new review feedback and push a fix if needed.",
    poll=poll_pr,
)
app.register_watcher(pr_watcher)
```

- When attaching a watch should snapshot existing items before the first poll, pass an async `seed(params, ctx)` function to `Watcher(seed=...)`
- When a poll needs a custom delay before the next check, pass `next_in=timedelta(...)` to `PollResult.noop` or `PollResult.emit`
- When the watched target finishes (such as a merged or closed PR), return `PollResult.complete(*events, state=...)` to emit any final events and mark the watch completed
- Calling `ctx.watch` again for the same `(watcher_id, key(params))` updates the existing watch on that session instead of creating a duplicate

### Delivery Policies

Every `Watcher` must set `delivery` explicitly to `"wake"`, `"stage"`, `"drop"`, or a callable `(DeliveryContext) -> DeliveryDecision`:

| Decision | Behavior |
| -------- | -------- |
| `"wake"` | Appends an `event` message to the transcript and starts a turn when the session is idle (spinning up cold sandboxes on demand). Events arriving mid-turn or during an approval wait until the session returns to idle; events on errored sessions stage instead. |
| `"stage"` | Holds the event in the session's staged inbox banner until you click `Wake agent`, click `Dismiss`, or send your next message (which flushes pending events into the transcript first). |
| `"drop"` | Discards the event. |

To prevent runaway loops, `"wake"` automatically downgrades to `"stage"` once `consecutive_auto_turns` reaches `watcher.max_auto_turns` (default `3`). Sending a user message, approving a tool call, or clicking `Wake agent` resets the counter.

```python
from hypergolic import DeliveryContext


def copilot_delivery(ctx: DeliveryContext):
    if ctx.event.kind == "copilot_feedback":
        return "wake"
    return "stage"
```

### Attaching Watches

Attach watches automatically from a tool or `after_tool` hook, or manually via the `watch` command:

```python
async def watch_published_pr(_inp, result, ctx):
    if result.meta and result.meta.get("action") == "publish":
        await ctx.watch("pr-reviews", {"pr_number": result.meta["pr_number"]})


app.after_tool("pull_request", watch_published_pr)
```

Inside a session with registered watchers, the agent can also run `watch list`, `watch start <watcher_id> --params '{"pr_number": 42}'`, and `watch cancel [watcher_id] [key] [--key K]`, and the UI header shows active watches with one-click cancel. Concluded sessions cancel active watches automatically.

To customize an inherited or extension-defined watcher in `~/.hypergolic/main.py`, use `override_watcher`, `append_watcher_prompt`, `prepend_watcher_prompt`, or `remove_watcher` on `app` or `project`.

## MCP Servers

Hypergolic supports the [Model Context Protocol](https://modelcontextprotocol.io/) for connecting external tool servers. MCP servers expose their own tools that the assistant can invoke.

### Configuration

Register MCP servers in your `main.py`:

```python
# stdio transport (spawns a local process)
app.register_mcp_server(
    "my-server",
    transport="stdio",
    command="npx",
    args=["-y", "@my-org/mcp-server"],
)

# HTTP transport
app.register_mcp_server(
    "my-api",
    transport="streamable_http",
    url="https://my-server.example.com/mcp",
    auth={"type": "token", "token_env_var": "MY_SERVER_TOKEN"},
)

# SSE transport
app.register_mcp_server(
    "my-sse-server",
    transport="sse",
    url="https://my-server.example.com/sse",
)
```

### Supported Transports

| Transport         | Fields                   | Description                                               |
| ----------------- | ------------------------ | --------------------------------------------------------- |
| `stdio`           | `command`, `args`, `env` | Spawns a local process and communicates over stdin/stdout |
| `streamable_http` | `url`, `auth`            | Connects to an HTTP endpoint                              |
| `sse`             | `url`, `auth`            | Connects via Server-Sent Events                           |

### Authentication

For HTTP-based transports, configure auth with a token read from an environment variable:

```python
app.register_mcp_server(
    "my-server",
    transport="streamable_http",
    url="https://my-server.example.com/mcp",
    auth={
        "type": "token",
        "token_env_var": "MY_SERVER_TOKEN",
        "token_header": "Authorization",
        "token_prefix": "Bearer",
    },
)
```

### Managing MCP Servers

The assistant can use the `mcp` command to list, enable, and disable MCP servers during a session. You can also manage them from the UI.

## Skills

Skills are packages of on-demand expertise. Each one materializes as a directory in the sandbox's `/tools`: the skill's prompt becomes `<id>/README.md`, which the assistant reads when the topic comes up, and the skill's tools become commands on `PATH`. The session's prompt carries only a one-line description per skill, so a skill costs almost nothing until it is read.

### Defining Skills

```python
from hypergolic import Skill, Tool

query_tool = Tool(
    id="query-api",
    name="Query API",
    description="Query the platform API for data",
    input_schema=QueryInput,
    run=run_query,
)

platform_skill = Skill(
    id="platform-expertise",
    name="Platform Expertise",
    description="Deep knowledge of the platform architecture and APIs",
    prompt_path="~/.hypergolic/prompts/skills/platform.md",
    tools=[query_tool],
)
app.register_skill(platform_skill)
```

Nothing needs turning on: the assistant finds `platform-expertise` via `apropos` (or `/tools/index.md`) and runs `platform-expertise --help` (or reads `/tools/platform-expertise/README.md`) when the work calls for it.

### Prompt Sources

Like all prompt-bearing objects, skills accept `prompt_path`, `prompt`, or `prompt_fn` (mutually exclusive):

```python
# From a markdown file
Skill(id="debug", name="Debug", description="...", prompt_path="~/.hypergolic/prompts/skills/debug.md")

# Inline
Skill(id="debug", name="Debug", description="...", prompt="You are a debugging expert...")

# Dynamic
Skill(id="debug", name="Debug", description="...", prompt_fn=lambda: build_debug_prompt())
```

## Roles

While skills are read on demand, a role sets the assistant's job.

### Defining Roles

```python
from hypergolic import Role

reviewer = Role(
    id="reviewer",
    name="Code Reviewer",
    prompt_path="~/.hypergolic/prompts/roles/reviewer.md",
    skills=[security_skill],   # Reachable in every session under this role
    tools=[ReviewTool],        # Scoped tools (`git` is already universal)
)
app.register_role(reviewer)
```

The `skills` field scopes which skills a session under this role can reach. The `tools` field scopes which tools are available under this role. The role's prompt follows the base prompt and your user guidance.

A session lands work only when it can reach the `land` command, usually by listing `LandTool` (from `hypergolic.contrib.tools.land`) in its role's `tools`. Without it, `git push origin HEAD:<branch>` is rejected and the session isn't told how to land.

### Child Conclusions

A dispatched child ends every turn by running `conclude`. Its input becomes the result of the parent's `dispatch` call. Each input has a `status`:

- `success`, `failure` and `suppressed` end the child.
- `awaiting_reply` keeps the child open for `dispatch --reply`.

If a child ends a turn without running `conclude`, it gets one reminder turn. If it still doesn't conclude, the dispatch returns an error that points the parent to the child's session in `history`. A child that is stopped mid-turn skips the reminder, and the dispatch returns `interrupted`.

By default, children use `summary` on `success`, `message` on the other statuses, and optional `options` on `awaiting_reply`. To change what a role's children return, set the role's `conclusion_schema` field to a Pydantic model, or to a union of models built with the `conclusion_schema()` function:

```python
from typing import Literal

from hypergolic import Failure, Role, Success, conclusion_schema


class Verdict(Success):
    verdict: Literal["ship", "hold"]
    notes: list[str] = []


release_checker = Role(
    id="release-checker",
    name="Release Checker",
    prompt_path="~/.hypergolic/prompts/roles/release-checker.md",
    conclusion_schema=conclusion_schema(Verdict, Failure),
)
```

Subclass `Success`, `Failure`, `Suppressed` or `AwaitingReply` (or `Done`, which adds an optional `summary` to `Success`) so each model has a `status` field. The harness rejects a schema with no `success`, `failure` or `suppressed` status. A parent tool reads the validated input from `DispatchResult.output`.

The `cmd` (shell) tool is not a role tool — it comes from the project's sandbox (see [Project Sandboxes](#project-sandboxes)), so you don't declare it on a role.

## Project Sandboxes

A sandbox is the containerized environment the agent runs shell commands in for a project. It is the safety boundary: a command executes inside a disposable container, so a prompt injection cannot reach the host. Configure one with a typed `ProjectSandbox` and attach it with `project.configure_sandbox(...)`.

`Container.image` is either a registry ref string or an authored `Image`: `base` becomes the Dockerfile's `FROM`, `steps` are verbatim Dockerfile instructions, and `context` (only needed when steps `COPY` local files) anchors those paths. Hypergolic owns the frame around the steps — required agent tooling (uv) is inserted after them while still root, and `user`, when set, is emitted last — so workspace images always satisfy the toolchain contract. A plain registry ref on a `skip_workspace_mount` infra container (postgres below) is pulled verbatim.

```python
from hypergolic.sandbox.model import (
    ProjectSandbox, Container, Image, Port, Healthcheck, Volume, Egress,
)

sandbox = ProjectSandbox(
    id="my-project-sandbox",
    containers=[
        Container(
            id="api",
            image=Image(
                base="python:3.13-bookworm",
                steps=["RUN pip install --no-cache-dir fastapi uvicorn"],
            ),
            environment={"DATABASE_URL": "postgresql://username:password@postgres:5432/mydb"},
            depends_on=["postgres"],
            expose=[Port(container=8000, name="api")],
            healthcheck=Healthcheck(test="curl -f http://localhost:8000/health"),
        ),
        Container(id="frontend", image="node:22-bookworm",
                  depends_on=["api"], expose=[Port(container=5173, name="frontend")]),
        Container(id="postgres", image="postgres:16", skip_workspace_mount=True,
                  environment={"POSTGRES_USER": "username", "POSTGRES_PASSWORD": "password",
                               "POSTGRES_DB": "mydb"}),
    ],
    volumes=[Volume(id="pgdata", mounts={"postgres": "/var/lib/postgresql/data"})],
    egress=Egress.Allow(["https://pypi.org", "https://registry.npmjs.org"]),
)
project.configure_sandbox(sandbox)
```

`configure_sandbox` compiles the model to a Compose file under `~/.hypergolic/sandboxes/<id>.compose.yaml` (a generated, version-controlled asset) and registers the project's `cmd` tool.

### How it behaves

- **No default container.** The agent execs into any container. With more than one, the `cmd` tool takes a required `container` argument (a typed enum of the declared ids); with one, it is omitted.
- **Shared `/app` mount.** The session's git dir is bind-mounted read-write at `/app` in every container — one shared tree. An edit made from one container is visible in the others and in the host workspace.
- **Read-only `/harness` mount.** The user's harness (`~/.hypergolic`) is bind-mounted read-only at `/harness` in every container, so the agent can inspect its own configuration (and the installed source under `/harness/.venv`) when troubleshooting. Activate the `troubleshooting` skill for guidance. Credentials and workspaces live _outside_ the harness in `~/.hypergolic_internals/` (`tokens/`, `workspaces/`) precisely so they are never exposed through this mount.
- **Dynamic ports.** `Port(container=N, name=...)` allocates a free host port per session (no collisions across concurrent sessions). The resolved endpoint is surfaced in the session context as `name http://localhost:<port>`.
- **Resource limits.** `Container(cpus=4, mem_limit="2g")` caps one container (Compose `cpus` / `mem_limit`). Unset means no limit, so one busy session can use every host core. A CPU quota does not change `nproc`, so the quota is also exported as `HG_CPUS` (rounded up); size test workers from it (`pytest -n "${HG_CPUS:-auto}"`). Past `mem_limit` the kernel OOM-kills, so cap JVM heaps (`-Xmx`) below it.
- **Project-level egress.** A single `Egress` policy is the agentic-escape boundary, enforced by a Squid proxy with domain-level allowlisting. `DenyAll` (default) blocks outbound; `Allow([...])` permits listed domains; `AllowAll` is unrestricted. Egress does not affect inter-container traffic — services always reach each other by name.

The `harness-sandbox` skill (under `harness-engineering`) helps author and reason about sandboxes, including dev-image, hot-reload, egress, and build-caching advice.

## Project Extensions

An extension keeps a project's harness config in the project's own repo, so a team can share its sandbox, tools, skills, and prompts. Each teammate loads it from their own `~/.hypergolic/main.py`.

Add a directory to the repo, such as `harness/`, with an `extension.py` that defines `extension`:

```python
# ~/code/storefront/harness/extension.py
from hypergolic import Extension, ExtensionContext, Project

from .tools import seed_data_tool


def build(ctx: ExtensionContext) -> Project:
    project = Project(
        id="storefront",
        name="Storefront",
        description="Storefront monorepo",
        git_root=str(ctx.repo),
        prompt_path=str(ctx.root / "PROMPT.md"),
    )
    project.register_tools([seed_data_tool])
    return project


extension = Extension(project=build)
```

Declare the extension's host dependencies in `pyproject.toml` next to `extension.py`. Use `[dependency-groups].dev` (or `[tool.hypergolic].dependencies`) when you want `[project].dependencies` to remain empty for repository security scanners:

```toml
[project]
name = "storefront-harness"
version = "0"
dependencies = []

[dependency-groups]
dev = ["hypergolic>=0.46,<1", "httpx>=0.27"]
```

Load the extension in `~/.hypergolic/main.py` and layer personal prompts, skill overrides, tools, sandbox tweaks, and merge gates onto the returned `Project` without forking team files:

```python
storefront = app.extend("~/code/storefront/harness")
storefront.append_prompt(path="~/.hypergolic/storefront/PROMPT.md")
storefront.append_skill_prompt("storefront-frontend", prompt="Keep components small.")
storefront.modify_skill("storefront-ops", add_tools=[personal_audit_tool])
storefront.modify_sandbox(lambda sb: sb.allow_egress("my-sandbox.internal"))
storefront.register_tools([github_tool])
storefront.merge_gates = [AgenticReview(), UserApproval()]
```

- **`ref`.** `app.extend` loads the extension from `main` by default (falling back to `origin/main` if local `main` is absent), using a sparse checkout under `~/.hypergolic_internals/extensions/`. Switching branches in the host checkout—even onto branches that predate the extension directory—does not affect your harness. Pass a ref string, a fallback sequence such as `ref=("main", "trunk")`, or `ref=None` to load the working tree during development. Pass `on_error="warn"` to surface load failures through `validate_app` instead of aborting `main.py` import.
- **Options and capabilities.** Pass a Pydantic model as `Extension(options=...)` to accept validated keyword arguments on `app.extend(...)` via `ctx.options` (`path`, `ref`, `on_error`, and `project_id` are reserved). Query host capabilities without mutating `App` using `ctx.has_tool(id)`, `ctx.has_skill(id)`, and `ctx.has_mcp_server(id)`.
- **Validation.** Every land to `/harness` or to a project's extension directory automatically validates and type-checks (`ty check`) the candidate before running review or approval gates. You can also run `validate_harness` directly from a session to check edits before pushing.
- **Imports.** Include an `__init__.py` and use relative imports (`from .tools import ...`).
- **Paths.** `ctx.repo` is the host git root (`git_root` must match it), and `ctx.root` is the materialized extension directory. Optional machine-specific mounts (`HostMount(..., optional=True)`) skip cleanly when absent on a teammate's host.
- **Dependencies.** `app.extend` validates `[project].dependencies`, `[dependency-groups].dev`, and `[tool.hypergolic].dependencies` against `~/.hypergolic` before importing and prints the `uv add` command when anything is missing.
- **Project MCP servers.** Extensions can register project-scoped MCP servers with `project.register_mcp_server(...)` and `project.mcp_approval_policy`. Global `app` servers win on ID collisions, and a project policy cannot weaken `app.mcp_approval_policy` on global servers.
- **Shared org plugins (`app.use`).** To share models (`app.set_models`, `app.register_models`), global MCP servers, roles, and reusable tool/skill exports across multiple projects, define `plugin = Plugin(setup=fn, options=...)` in `plugin.py` (or in a local Python module) and load it with `exports = app.use(path_or_plugin, ref="main", **options)`.
- **Gates.** A land that changes files in the extension directory runs `ValidateHarness` first, then the project's `merge_gates` and `harness_merge_gates` (minus `Check` gates, which run in the `/harness` sandbox).
- **Trust.** Harness gates only cover lands made through Hypergolic. Anyone who can push to the extension's `ref` can change the tools that run in every teammate's harness, so protect that branch.

## Session History

The `history` tool searches across past sessions. It lists sessions, reads and searches prior messages and tool calls, and runs raw SQL on a read-only login.

## Headless Runs (`hypergolic run`)

Drive one agent turn from the shell, no UI attached:

```bash
hypergolic run --project my-project --model fable \
    --message "Reply back with hello world"
```

The command loads your harness (`~/.hypergolic/main.py`) fresh in its own
process, so it exercises uncommitted prompt/tool/config edits _before_ you
restart the long-running server — ideal for smoke-testing harness changes.
The session is a normal one (own workspace + sandbox, visible in the UI and
history afterwards), with two differences:

- **Approvals auto-deny.** There is no human attached; approval-gated tool
  calls are denied with guidance, like dispatched child sessions.
- **One turn per invocation.** The final `end_turn` content is printed;
  everything else is queryable in history.

By default the workspace and sandbox are torn down after the turn. Keep them
alive to iterate:

```bash
hypergolic run --project my-project --no-conclude -m "Look at src/foo.py"
# Session (CX...)
hypergolic run --session CX... -m "Now refactor it"          # follow-up turn
hypergolic run --session CX... -m "Thanks, done" --conclude  # tear down
```

`--json` emits machine-readable output (`session_id`, `outcome`, `content`,
`stop_reason`); the exit code is non-zero when the turn errors. `--project` defaults to the App's `default_project` (if set), `--model`
defaults to the App's `default_model`, `--base-branch` to the project's current branch, and
`--content-json` accepts a content-block list when plain `--message` text
isn't enough.

## Writing Prompts

Every line in an always-on prompt (system, user, role, project) is paid on every message of every session. Hypergolic's built-in `writing-prompts` skill encodes the same principles used across its own prompts:

### Cut tokens ruthlessly

- **Justify always-on lines.** If guidance only applies sometimes, move it into a skill, subskill, or tool `--help`.
- **Skip what frontier models already do.** Cut persona boilerplate ("You have deep expertise in..."), generic software engineering advice ("read the code before editing", "check for edge cases"), politeness, and decorative bold labels. If removing a line wouldn't change behavior, cut it.
- **Don't encode one-offs.** A single past mistake does not belong permanently in your system prompt.
- **Point at the source of truth.** Reference code paths or `--help` instead of restating APIs and commands that will drift.

### Write clear, scannable rules

- **Put the condition first.** Lead with when a rule applies ("When editing migrations, run `bin/db-check`") so the agent skips non-matching rules quickly.
- **One instruction per bullet.** Include a brief reason only when it helps the agent generalize; cut reasons that merely justify the rule.
- **Use one term per concept.** Match the names the code and commands actually use (`dispatch`, `conclude`, merge gate, subskill).

### Shape skills for progressive disclosure

A skill costs nothing until activated, then stays in context for the rest of the turn:

- Make the parent skill a short map that handles the 80% case on its own.
- Split specialized branches into subskills whose descriptions state *when* to activate them ("publish a PR to GitHub"), not just what they contain ("PR details").
- Tag tool and skill descriptions with words a stuck agent would search via `apropos` (synonyms, domain nouns, failure symptoms).

### Scope each prompt type to its job

- **Project prompts** — Stack, how to run checks, non-obvious conventions, and off-limits paths. Keep it short enough that you'd happily read every line yourself:

```markdown
# My App

Python 3.14, FastAPI, SQLAlchemy, Alembic, Pydantic 2.

- Run `bin/check` (ruff, ty, pytest) before landing
- Never edit `src/app/generated/`
- Use `uv`, never `pip`
```

- **Role prompts** — Boundaries and output contract rather than personality. State what the role owns, what it must *not* do (e.g., a reviewer comments without editing files), and the format of its deliverable.
- **Workflow state prompts** — Self-contained when `truncate_on_entry` is set. Name the incoming artifacts, define the required output, and state the exact conditions for each transition. Skip lecturing the model on how to do the underlying work.

### Iterating

Watch where sessions repeatedly stall, re-discover the same facts, or miss a tool — those are the real gaps worth fixing. Use `recap` sessions at conclusion to spot patterns across transcripts, and `hypergolic run` to smoke-test prompt edits before restarting your harness. When having the agent draft prompts for you, it can also dispatch the built-in `editor` role to tighten prose before landing.
