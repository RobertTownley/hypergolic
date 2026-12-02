import asyncio
from abc import abstractmethod
from typing import TYPE_CHECKING, ClassVar, NotRequired, TypedDict
from weakref import WeakKeyDictionary

import boto3
import httpx2
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock
from anthropic.lib.bedrock import AsyncAnthropicBedrockMantle
from anthropic.types import MessageParam, ModelParam
from pydantic import BaseModel, ConfigDict

from hypergolic.config.settings import settings
from hypergolic.converse.client import AsyncConverse
from hypergolic.gemini.client import AsyncGemini

if TYPE_CHECKING:
    from hypergolic.config.models import Model

AsyncClient = AsyncAnthropic | AsyncAnthropicBedrock | AsyncAnthropicBedrockMantle | AsyncGemini | AsyncConverse

class _CreateKwargs(TypedDict):
    max_tokens: int
    model: ModelParam
    messages: list[MessageParam]
    system: NotRequired[str]


_HeaderItems = tuple[tuple[str, str], ...]
_CacheKey = tuple[str, tuple[tuple[str, object], ...], _HeaderItems]

# The SDK default is a flat 10 minutes, so a hung request (Bedrock accepting
# the connection but never sending response headers) stalls a session for 10
# minutes before the retry loop sees it. A 2-minute read timeout still
# tolerates slow first tokens on large cached contexts; live streams emit
# events far more often than that.
REQUEST_TIMEOUT = httpx2.Timeout(connect=15.0, read=120.0, write=120.0, pool=60.0)


# Cache one client per (event loop, provider configuration): httpx pools bind
# their primitives to the loop that opens their connections, so a cached
# client must never cross loops (the CLI runs two — main + broker thread).
_client_caches: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[_CacheKey, AsyncClient]] = (
    WeakKeyDictionary()
)
_no_loop_cache: dict[_CacheKey, AsyncClient] = {}


def _client_cache() -> dict[_CacheKey, AsyncClient]:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return _no_loop_cache
    return _client_caches.setdefault(loop, {})


class Provider(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: ClassVar[str] = "Provider"
    uses_aws_auth: ClassVar[bool] = False

    headers: dict[str, str] | None = None

    @property
    def sso_profile(self) -> str | None:
        return None

    def cache_key(self) -> _CacheKey:
        fields = tuple(
            (field, getattr(self, field))
            for field in type(self).model_fields
            if field != "headers"
        )
        return (type(self).__name__, fields, tuple(sorted((self.headers or {}).items())))

    @abstractmethod
    def create_client(self) -> AsyncClient: ...

    def client(self) -> AsyncClient:
        cache = _client_cache()
        key = self.cache_key()
        client = cache.get(key)
        if client is None:
            client = self.create_client()
            cache[key] = client
        return client


class Anthropic(Provider):
    name: ClassVar[str] = "Anthropic"

    api_key: str | None = None
    base_url: str | None = None

    def create_client(self) -> AsyncAnthropic:
        return AsyncAnthropic(
            api_key=self.api_key or settings.HYPERGOLIC_API_KEY,
            base_url=self.base_url or settings.HYPERGOLIC_BASE_URL,
            # We run our own retry loop (with partial-message persistence and
            # session status broadcasting) in `messages.conversation.retry`, so
            # disable the SDK's built-in retries to avoid double-retrying.
            max_retries=0,
            timeout=REQUEST_TIMEOUT,
            default_headers=self.headers,
        )


class _AwsProvider(Provider):
    uses_aws_auth: ClassVar[bool] = True

    aws_profile: str | None = None
    aws_region: str | None = None

    @property
    def sso_profile(self) -> str | None:
        return self.aws_profile


class _AnthropicAwsProvider(_AwsProvider):
    @abstractmethod
    def _sdk_class(self) -> type[AsyncAnthropicBedrock] | type[AsyncAnthropicBedrockMantle]: ...

    def create_client(self) -> AsyncAnthropicBedrock | AsyncAnthropicBedrockMantle:
        return self._sdk_class()(
            aws_region=self.aws_region,
            aws_access_key=settings.AWS_ACCESS_KEY_ID or None,
            aws_secret_key=settings.AWS_SECRET_ACCESS_KEY or None,
            aws_session_token=settings.AWS_SESSION_TOKEN or None,
            aws_profile=self.aws_profile,
            max_retries=0,
            timeout=REQUEST_TIMEOUT,
            default_headers=self.headers,
        )


class Bedrock(_AnthropicAwsProvider):
    name: ClassVar[str] = "Bedrock"

    def _sdk_class(self) -> type[AsyncAnthropicBedrock]:
        return AsyncAnthropicBedrock


class Mantle(_AnthropicAwsProvider):
    name: ClassVar[str] = "Mantle"

    def _sdk_class(self) -> type[AsyncAnthropicBedrockMantle]:
        return AsyncAnthropicBedrockMantle


class BedrockConverse(_AwsProvider):
    name: ClassVar[str] = "Bedrock Converse"

    def create_client(self) -> AsyncConverse:
        session = boto3.Session(
            profile_name=self.aws_profile,
            region_name=self.aws_region,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID or None,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY or None,
            aws_session_token=settings.AWS_SESSION_TOKEN or None,
        )
        region = self.aws_region or session.region_name
        if not region:
            raise ValueError("BedrockConverse needs aws_region or a profile with a default region")
        return AsyncConverse(
            httpx2.AsyncClient(timeout=REQUEST_TIMEOUT), session, region, self.headers or {},
        )


class Gemini(Provider):
    name: ClassVar[str] = "Gemini"

    api_key: str | None = None
    base_url: str | None = None

    def create_client(self) -> AsyncGemini:
        return AsyncGemini(httpx2.AsyncClient(
            base_url=self.base_url or settings.HYPERGOLIC_GEMINI_BASE_URL,
            headers={
                "x-goog-api-key": self.api_key or settings.GEMINI_API_KEY,
                **(self.headers or {}),
            },
            timeout=REQUEST_TIMEOUT,
        ))


def reset_client_cache() -> None:
    """Drop all cached clients so the next `Provider.client` rebuilds them.

    Clients are built once and cached for the process lifetime. Bedrock clients
    using SSO / instance profiles refresh credentials per-request via botocore,
    so they do not need invalidation; static AWS keys are frozen until this is
    called. Primarily used by tests.
    """
    _client_caches.clear()
    _no_loop_cache.clear()


async def generate_text(
    *,
    system: str,
    messages: list[MessageParam],
    max_tokens: int,
    model: Model,
) -> str | None:
    client = model.provider.client()
    kwargs: _CreateKwargs = {
        "max_tokens": max_tokens,
        "model": model.id,
        "messages": messages,
    }
    # An empty system prompt is an empty text block on the wire, which some
    # proxies reject outright ("text content blocks must be non-empty").
    if system.strip():
        kwargs["system"] = system
    response = await client.messages.create(**kwargs)
    text = "".join(
        getattr(b, "text", "")
        for b in response.content
        if getattr(b, "type", None) == "text"
    ).strip()
    return text or None
