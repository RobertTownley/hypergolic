# Installation

## Requirements
- Python 3.14+
- MacOS (primarily; Linux might work but I've never tested it)
- Docker (or [OrbStack](https://orbstack.dev/))

## Install Dependencies

```bash
# uv (Python package manager)
curl -LsSf https://astral.sh/uv/install.sh | sh
```

## Install Hypergolic

```bash
uv tool install hypergolic
```

## Set Environment Variables

Hypergolic needs an API key and base URL. Add these to your shell profile (`~/.zshrc`, `~/.bashrc`, etc.) so they persist across sessions:

```bash
export HYPERGOLIC_API_KEY="your-api-key"
export HYPERGOLIC_BASE_URL="https://api.anthropic.com"
```

You can get an API key at [console.anthropic.com](https://console.anthropic.com/).

### Models

Hypergolic ships four Anthropic models: `haiku`, `sonnet` (the default), `opus`, and `fable`. To offer
your own list, pass `models` to `App` in `~/.hypergolic/main.py`. The list replaces the defaults:

```python
from hypergolic import Anthropic, App, Bedrock, Model, Pricing

proxy = Anthropic(headers={"x-team": "platform"})

app = App(
    models=[
        Model(
            key="sonnet",
            label="Claude Sonnet 5.5",
            id="claude-sonnet-5-5",
            provider=proxy,
            pricing=Pricing(input=3.0, output=15.0, cache_write=3.75, cache_read=0.30),
        ),
        Model(
            key="opus",
            label="Claude Opus 5.5",
            id="claude-opus-5-5",
            provider=proxy,
            pricing=Pricing(input=5.0, output=25.0, cache_write=6.25, cache_read=0.50),
            prompt="Prefer small, reviewable commits.",
        ),
        Model(
            key="fable-bedrock",
            label="Claude Fable 5.2 (Bedrock)",
            id="us.anthropic.claude-fable-5-2",
            provider=Bedrock(aws_profile="your-sso-profile", aws_region="us-east-1"),
            pricing=Pricing(input=10.0, output=50.0, cache_write=12.5, cache_read=1.0),
        ),
    ],
    default_model="sonnet",
    utility_model="sonnet",
)
```

Each `Model` has a `key` (used by sessions, the CLI, and `dispatch`), a display `label`, the
provider's model `id`, a `provider`, and `pricing` in USD per million tokens. Optional fields are
`max_tokens` (default 64000), `adaptive_thinking` (default `True`), `effort` (`low`, `medium`,
`high`, `xhigh`, or `max`; default unset), `efforts` (tuple of supported effort levels; inferred
from the provider when omitted), and `prompt` or `prompt_path`, which adds a "Model prompt" block
to the system prompt of that model's sessions. `effort` sets the model's default
`output_config.effort`; users can override effort per session in the UI, and `dispatch` inherits
the parent session's effort unless `--effort` is passed.

`default_model` names the model for new sessions. `utility_model` runs background calls such as
session descriptions. Both must be keys in `models`. You can also set `default_role` and
`default_project` on `App` to choose the default role and project for new sessions.

Providers:

- `Anthropic(api_key=None, base_url=None)`: the Anthropic API or a compatible proxy such as
  LiteLLM. Unset values fall back to `HYPERGOLIC_API_KEY` and `HYPERGOLIC_BASE_URL`.
- `Bedrock(aws_profile=None, aws_region=None)`: native AWS Bedrock.
- `Mantle(aws_profile=None, aws_region=None)`: Anthropic's managed AWS gateway.
- `BedrockConverse(aws_profile=None, aws_region=None)`: Bedrock's Converse API, for non-Claude
  models such as Amazon Ergo and Nova. Use an inference profile id such as
  `global.amazon.ergo-1.0`. Encrypted reasoning is replayed on every turn but not shown, and
  `adaptive_thinking` and `effort` have no effect.
- `Gemini(api_key=None, base_url=None)`: Google's Gemini API. Unset values fall back to
  `GEMINI_API_KEY` and `HYPERGOLIC_GEMINI_BASE_URL`. With thinking enabled, `effort` of `low` or
  `medium` sets `thinking_level`; other values use `high`.

Every provider accepts `headers`, which it sends on every request. Models that share a provider
share one client. Unset AWS values use the default AWS credential chain. With AWS SSO, run
`aws sso login --profile <name>` first. Changes apply after `restart`.

### Database

Hypergolic runs on PostgreSQL. By default it manages its own: at launch it
starts a pinned `postgres` container on the Docker runtime that sessions
already require (data persists on the `hypergolic-pgdata` volume, bound to
`127.0.0.1:54320`). If Docker isn't running, the launcher offers to start it.
No configuration is required.

To use your own Postgres instead, set `HYPERGOLIC_DATABASE_URL`:

```bash
export HYPERGOLIC_DATABASE_URL="postgresql://user:password@host:5432/hypergolic"
```

The runtime routes ORM work over `asyncpg` for genuine non-blocking I/O
(concurrency is bounded by the connection pool rather than a thread pool),
while schema migrations run over the synchronous `psycopg` driver — both are
derived automatically from the same URL — writing the driver yourself
(`postgresql+asyncpg://...` or `postgresql+psycopg://...`) works too. Point the
URL at an existing, empty database; Hypergolic creates the schema on first
launch but not the database itself.

## Initialize Your Assistant

```bash
hypergolic init
```

This creates `~/.hypergolic/` with a `main.py` that loads Hypergolic's built-in defaults — built-in commands (git, review, land, history), prompts, skills, roles, and workflows — via `app.use_defaults()`. The defaults live in the installed `hypergolic` package and are loaded from there, so `main.py` stays small and you customize by overriding rather than copying. `init` also sets up a `uv` virtual environment and adds a shell alias so you can launch with `h`.

Restart your shell (or run the `source` command printed by init).

## Verify Installation

```bash
h
```

This launches the assistant, running database migrations, starting the local server, and opening the desktop window.

## Updating

```bash
uv tool install --upgrade hypergolic
hypergolic update
```

The first command updates the `hypergolic` package. The second re-pins your harness to the new version and re-syncs its environment. Because the built-in defaults ship with the package and are loaded via `app.use_defaults()`, improved tools and prompts arrive automatically with the upgrade — nothing is copied into `~/.hypergolic`, and your files are never touched.

## Development Installation

To work on Hypergolic itself:

```bash
git clone https://github.com/RobertTownley/hypergolic.git
cd hypergolic
uv sync
```

Turn on dev mode and point your harness at the checkout. `init` rewrites `~/.hypergolic/pyproject.toml` to install the checkout as an editable dependency:

```bash
export HYPERGOLIC_DEV_MODE=true
uv run hypergolic init
```

If this is your first `init`, restart your shell so the `h` alias exists, and export `HYPERGOLIC_DEV_MODE` again. Then launch. Dev mode rebuilds the UI from source on each launch:

```bash
h
```

To keep dev mode on across shells, add the `export` line to your shell profile.
