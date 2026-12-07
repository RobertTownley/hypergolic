import asyncio
import threading
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest
from anthropic import BadRequestError

from hypergolic import (
    Anthropic,
    Bedrock,
    BedrockConverse,
    Gemini,
    Mantle,
    Model,
    Pricing,
)
from hypergolic.config.models import DEFAULT_MODELS
from hypergolic.config.settings import settings
from hypergolic.converse.client import AsyncConverse
from hypergolic.gemini.client import AsyncGemini
from hypergolic.providers import (
    REQUEST_TIMEOUT,
    AsyncClient,
    Provider,
    generate_text,
    reset_client_cache,
)

_PRICING = Pricing(input=1.0, output=2.0, cache_write=1.0, cache_read=0.1)


def _model(provider: Provider | None = None, **kwargs) -> Model:
    return Model(
        key=kwargs.pop("key", "m"),
        label=kwargs.pop("label", "M"),
        id=kwargs.pop("id", "m-1"),
        provider=provider or Anthropic(),
        pricing=_PRICING,
        **kwargs,
    )


def _response(text: str = "result") -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    return response


async def _gen(create: AsyncMock, **kwargs):
    """Call generate_text with defaults against a mocked messages.create."""
    model = kwargs.pop("model", _model())
    with patch.object(Anthropic, "client") as mock_client:
        mock_client.return_value.messages.create = create
        return await generate_text(
            system=kwargs.pop("system", "sys"),
            messages=kwargs.pop("messages", [{"role": "user", "content": "Hi"}]),
            max_tokens=kwargs.pop("max_tokens", 100),
            model=model,
            **kwargs,
        )


@pytest.fixture
def fresh_client_cache():
    reset_client_cache()
    yield
    reset_client_cache()


def test_anthropic_client_disables_sdk_retries(fresh_client_cache):
    with patch("hypergolic.providers.AsyncAnthropic") as mock_cls:
        Anthropic().client()
    kwargs = mock_cls.call_args.kwargs
    assert kwargs["max_retries"] == 0
    assert kwargs["timeout"] is REQUEST_TIMEOUT
    assert kwargs["default_headers"] is None


def test_anthropic_explicit_credentials_override_settings(fresh_client_cache):
    with (
        patch.object(settings, "HYPERGOLIC_API_KEY", "env-key"),
        patch("hypergolic.providers.AsyncAnthropic") as mock_cls,
    ):
        Anthropic(api_key="k", base_url="https://proxy.example").client()
        Anthropic().client()
    first, second = mock_cls.call_args_list
    assert first.kwargs["api_key"] == "k"
    assert first.kwargs["base_url"] == "https://proxy.example"
    assert second.kwargs["api_key"] == "env-key"


def test_bedrock_client(fresh_client_cache):
    with (
        patch.object(settings, "AWS_ACCESS_KEY_ID", "AKID"),
        patch.object(settings, "AWS_SECRET_ACCESS_KEY", "secret"),
        patch.object(settings, "AWS_SESSION_TOKEN", ""),
        patch("hypergolic.providers.AsyncAnthropicBedrock") as mock_cls,
    ):
        Bedrock(aws_region="us-west-2", aws_profile="sso").client()
    kwargs = mock_cls.call_args.kwargs
    assert kwargs["aws_region"] == "us-west-2"
    assert kwargs["aws_access_key"] == "AKID"
    assert kwargs["aws_secret_key"] == "secret"
    assert kwargs["aws_session_token"] is None
    assert kwargs["aws_profile"] == "sso"
    assert kwargs["max_retries"] == 0
    assert kwargs["timeout"] is REQUEST_TIMEOUT


def test_mantle_client_uses_mantle_sdk(fresh_client_cache):
    with patch("hypergolic.providers.AsyncAnthropicBedrockMantle") as mock_cls:
        Mantle(aws_profile="fable-sso").client()
    assert mock_cls.call_args.kwargs["aws_profile"] == "fable-sso"


def test_gemini_client(fresh_client_cache):
    with patch.object(settings, "GEMINI_API_KEY", "k"):
        client = Gemini(headers={"x-a": "1"}).client()
    assert isinstance(client, AsyncGemini)
    assert client.messages._http.headers["x-goog-api-key"] == "k"
    assert client.messages._http.headers["x-a"] == "1"


def test_shared_provider_shares_client(fresh_client_cache):
    provider = Anthropic(headers={"x-client": "hypergolic"})
    a, b = _model(provider, key="a"), _model(provider, key="b")
    with patch("hypergolic.providers.AsyncAnthropic") as mock_cls:
        assert a.provider.client() is b.provider.client()
    mock_cls.assert_called_once()
    assert mock_cls.call_args.kwargs["default_headers"] == {"x-client": "hypergolic"}


def test_headers_split_cache(fresh_client_cache):
    with patch("hypergolic.providers.AsyncAnthropic") as mock_cls:
        Anthropic(headers={"x-a": "1"}).client()
        Anthropic(headers={"x-a": "2"}).client()
        Anthropic().client()
    assert mock_cls.call_count == 3


def test_equal_providers_share_client(fresh_client_cache):
    with patch("hypergolic.providers.AsyncAnthropicBedrock", side_effect=lambda **kw: MagicMock()):
        assert Bedrock(aws_profile="p").client() is Bedrock(aws_profile="p").client()
        assert Bedrock(aws_profile="p").client() is not Bedrock(aws_profile="q").client()


@pytest.mark.parametrize(
    "provider,aws,profile",
    [
        (Anthropic(), False, None),
        (Gemini(), False, None),
        (Bedrock(aws_profile="p"), True, "p"),
        (Mantle(aws_profile="p"), True, "p"),
        (BedrockConverse(aws_profile="p"), True, "p"),
    ],
)
def test_aws_auth_and_sso_profile(provider, aws, profile):
    assert provider.uses_aws_auth is aws
    assert provider.sso_profile == profile


def test_provider_names():
    assert [p.name for p in (Anthropic(), Bedrock(), Mantle(), Gemini(), BedrockConverse())] == [
        "Anthropic", "Bedrock", "Mantle", "Gemini", "Bedrock Converse",
    ]


def test_bedrock_converse_client_uses_the_configured_region(fresh_client_cache):
    client = BedrockConverse(aws_region="us-east-2", headers={"x-a": "1"}).client()
    assert isinstance(client, AsyncConverse)
    assert client.region == "us-east-2"


def test_default_models():
    assert [m.key for m in DEFAULT_MODELS] == ["haiku", "sonnet", "opus", "fable"]
    assert [m.id for m in DEFAULT_MODELS] == [
        "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2",
    ]
    assert all(isinstance(m.provider, Anthropic) for m in DEFAULT_MODELS)


def test_thinking_config():
    for model in DEFAULT_MODELS:
        assert model.thinking_config() == {"type": "adaptive", "display": "summarized"}
    pricing = Pricing(input=1.0, output=1.0, cache_write=1.0, cache_read=1.0)
    plain = Model(key="plain", label="Plain", id="m", pricing=pricing, adaptive_thinking=False)
    assert plain.thinking_config() == {"type": "disabled"}


def test_model_rejects_prompt_and_prompt_path():
    with pytest.raises(ValueError, match="set prompt or prompt_path, not both"):
        _model(prompt="p", prompt_path="/tmp/p.md")


async def test_generate_text_returns_text():
    create = AsyncMock(return_value=_response("Hello world"))
    result = await _gen(create, system="You are helpful.")

    assert result == "Hello world"
    call_kwargs = create.call_args[1]
    assert call_kwargs["system"] == "You are helpful."
    assert call_kwargs["max_tokens"] == 100
    assert call_kwargs["messages"] == [{"role": "user", "content": "Hi"}]


@pytest.mark.parametrize("system", ["", "   "], ids=["empty", "whitespace"])
async def test_generate_text_omits_blank_system(system):
    create = AsyncMock(return_value=_response())
    await _gen(create, system=system)

    # An empty system prompt is an empty text block on the wire, which some
    # proxies reject with a 400.
    assert "system" not in create.call_args[1]


@pytest.mark.parametrize("content", [[], [_response("   \n  ").content[0]]],
                         ids=["empty", "whitespace-only"])
async def test_generate_text_returns_none_on_blank_output(content):
    response = MagicMock()
    response.content = content
    assert await _gen(AsyncMock(return_value=response)) is None


async def test_generate_text_uses_model_id():
    create = AsyncMock(return_value=_response())
    await _gen(create, model=_model(id="claude-opus-5-5"))
    assert create.call_args[1]["model"] == "claude-opus-5-5"


def _bad_request_error(message: str) -> BadRequestError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(400, request=request)
    body = {
        "type": "error",
        "error": {"type": "invalid_request_error", "message": message},
    }
    return BadRequestError(message, response=response, body=body)


async def test_generate_text_propagates_bad_request():
    create = AsyncMock(side_effect=_bad_request_error("max_tokens too large"))
    with pytest.raises(BadRequestError):
        await _gen(create)
    assert create.call_count == 1


async def test_aws_request_signing_runs_off_event_loop():
    # botocore credential resolution inside signing can hit disk and the
    # network; it must not run on the event loop thread.
    client = Bedrock(aws_region="us-east-1").create_client()
    seen: dict[str, int] = {}

    def fake_get_auth_headers(**kwargs) -> dict[str, str]:
        seen["thread"] = threading.get_ident()
        return {"Authorization": "sig"}

    request = httpx2.Request("POST", "https://bedrock.example.com", content=b"{}")
    with patch("anthropic.lib.bedrock._client.get_auth_headers", fake_get_auth_headers):
        await client._prepare_request(request)

    assert seen["thread"] != threading.get_ident()
    assert request.headers["Authorization"] == "sig"


async def test_client_cache_is_per_event_loop(fresh_client_cache):
    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "k"}, clear=False):
        here = Anthropic().client()
        assert Anthropic().client() is here

        seen: list[AsyncClient] = []
        t = threading.Thread(
            target=lambda: seen.append(
                asyncio.run(_client_on_this_loop())
            )
        )
        t.start()
        t.join()
    assert seen and seen[0] is not here


async def _client_on_this_loop():
    return Anthropic().client()
