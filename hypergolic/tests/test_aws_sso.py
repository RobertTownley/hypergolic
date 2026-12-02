import ast
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from botocore.exceptions import TokenRetrievalError

from hypergolic import App, SsoConfig, aws_sso
from hypergolic.aws_sso import (
    actionable_sso_error,
    attempt_sso_login,
    ensure_sso_session,
)
from hypergolic.harness.app.state import app_context

MAX_ATTEMPTS = SsoConfig().max_login_attempts


class _FakeProc:
    def __init__(self, returncode: int = 0):
        self.returncode = returncode

    async def communicate(self):
        return b"output", None


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


@pytest.fixture(autouse=True)
def _fresh_throttles(monkeypatch):
    for name in ("_login_failures", "_next_login_allowed", "_last_probe"):
        monkeypatch.setattr(aws_sso, name, {})


@pytest.fixture
def aws_cli():
    with patch("hypergolic.aws_sso.asyncio.create_subprocess_exec", AsyncMock(return_value=_FakeProc())) as run:
        yield run


@pytest.fixture
def probe():
    with patch("hypergolic.aws_sso._probe_token", return_value=None) as probe:
        yield probe


@pytest.fixture
def clock():
    with patch.object(aws_sso, "time", _Clock()) as clock:
        yield clock


def test_no_module_level_botocore_import():
    body = ast.parse(Path(aws_sso.__file__).read_text()).body
    imported = [node.module or "" for node in body if isinstance(node, ast.ImportFrom)]
    imported += [
        alias.name
        for node in body
        if isinstance(node, ast.Import)
        for alias in node.names
    ]
    assert not [name for name in imported if name.startswith("botocore")]


async def test_login_passes_the_profile(aws_cli):
    assert await attempt_sso_login("rr-nonprod") is True

    assert aws_cli.call_args.args == ("aws", "sso", "login", "--profile", "rr-nonprod")


async def test_login_without_a_profile_omits_the_flag(aws_cli):
    assert await attempt_sso_login(None) is True

    assert aws_cli.call_args.args == ("aws", "sso", "login")


async def test_login_fails_when_the_cli_is_missing(aws_cli):
    aws_cli.side_effect = FileNotFoundError("aws")

    assert await attempt_sso_login("p") is False


async def test_login_is_throttled_per_profile(aws_cli):
    assert await attempt_sso_login("a") is True
    assert await attempt_sso_login("a") is False
    assert await attempt_sso_login("b") is True

    assert aws_cli.call_count == 2


async def test_login_is_gated_by_the_auto_login_setting(aws_cli):
    with app_context(App(sso=SsoConfig(auto_login=False))):
        assert await attempt_sso_login("p") is False

    aws_cli.assert_not_called()


async def test_failed_login_backs_off_then_allows_retry(aws_cli, clock):
    aws_cli.return_value = _FakeProc(returncode=1)

    assert await attempt_sso_login("p") is False
    clock.now += aws_sso.LOGIN_THROTTLE_SECONDS + 1
    assert await attempt_sso_login("p") is False
    assert aws_cli.call_count == 1

    clock.now += aws_sso.LOGIN_THROTTLE_SECONDS * 2
    assert await attempt_sso_login("p") is False
    assert aws_cli.call_count == 2


async def test_login_gives_up_after_max_consecutive_failures(aws_cli, clock):
    aws_cli.return_value = _FakeProc(returncode=1)

    for _ in range(MAX_ATTEMPTS + 1):
        assert await attempt_sso_login("p") is False
        clock.now += 100_000

    assert aws_cli.call_count == MAX_ATTEMPTS
    message = str(actionable_sso_error("p"))
    assert "gave up" in message
    assert "aws sso login --profile p" in message


async def test_successful_login_resets_the_failure_count(aws_cli, clock):
    aws_cli.side_effect = [_FakeProc(returncode=1), _FakeProc()]

    assert await attempt_sso_login("p") is False
    clock.now += 10_000
    assert await attempt_sso_login("p") is True

    assert "p" not in aws_sso._login_failures


async def test_dead_token_triggers_login(probe, aws_cli):
    probe.side_effect = TokenRetrievalError(provider="sso", error_msg="Token has expired and refresh failed")

    assert await ensure_sso_session("p") is True

    aws_cli.assert_awaited_once()


async def test_fresh_token_skips_login(probe, aws_cli):
    assert await ensure_sso_session("p") is False

    aws_cli.assert_not_called()


async def test_probe_is_throttled(probe):
    await ensure_sso_session("p")
    await ensure_sso_session("p")

    assert probe.call_count == 1


async def test_successful_probe_rearms_an_exhausted_login(probe):
    aws_sso._login_failures["p"] = MAX_ATTEMPTS
    aws_sso._next_login_allowed["p"] = 10**12

    assert await ensure_sso_session("p") is False

    assert not aws_sso.login_attempts_exhausted("p")
    assert "p" not in aws_sso._next_login_allowed


def test_actionable_error_omits_the_flag_without_a_profile():
    assert "`aws sso login`" in str(actionable_sso_error(None))
