import asyncio
import json
from collections.abc import AsyncIterator
from types import TracebackType
from typing import Any
from urllib.parse import quote

import boto3
import httpx2
from anthropic import APIConnectionError
from anthropic.types import Message
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.eventstream import EventStreamBuffer

from hypergolic.converse.wire import (
    Accumulator,
    incomplete_error,
    request_body,
    status_error,
    stream_exception,
)


class ConverseStream:
    def __init__(self, client: AsyncConverse, kwargs: dict[str, Any]):
        self._client = client
        self._model = kwargs["model"]
        self._body = json.dumps(request_body(**kwargs)).encode()
        self._request: httpx2.Request | None = None
        self._response: httpx2.Response | None = None
        self._acc = Accumulator(self._model)

    async def __aenter__(self) -> ConverseStream:
        request = self._request = await self._client.signed_request(self._model, self._body)
        try:
            response = await self._client.http.send(request, stream=True)
        except httpx2.TransportError as exc:
            raise APIConnectionError(message=f"Converse connection error: {exc}", request=request) from exc
        if response.status_code != 200:
            await response.aread()
            await response.aclose()
            raise status_error(response)
        self._response = response
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None,
    ) -> None:
        if self._response is not None:
            await self._response.aclose()

    def __aiter__(self) -> AsyncIterator[Any]:
        return self._events()

    async def _events(self) -> AsyncIterator[Any]:
        assert self._response is not None and self._request is not None
        buffer = EventStreamBuffer()
        async for chunk in self._response.aiter_bytes():
            buffer.add_data(chunk)
            for frame in buffer:
                headers = frame.headers
                if headers.get(":message-type") != "event":
                    kind = headers.get(":exception-type") or headers.get(":error-code") or "unknownException"
                    raise stream_exception(self._request, kind, frame.payload)
                for event in self._acc.feed(headers.get(":event-type", ""), json.loads(frame.payload or b"{}")):
                    yield event

    @property
    def current_message_snapshot(self) -> Message:
        return self._acc.message()

    async def get_final_message(self) -> Message:
        assert self._request is not None
        if self._acc.stop is None:
            raise incomplete_error(self._request)
        return self._acc.message()


class ConverseMessages:
    def __init__(self, client: AsyncConverse):
        self._client = client

    def stream(self, **kwargs: Any) -> ConverseStream:
        return ConverseStream(self._client, kwargs)

    async def create(self, **kwargs: Any) -> Message:
        async with self.stream(**kwargs) as stream:
            async for _ in stream:
                pass
            return await stream.get_final_message()


class AsyncConverse:
    def __init__(self, http: httpx2.AsyncClient, session: boto3.Session, region: str, headers: dict[str, str]):
        self.http = http
        self.region = region
        self.messages = ConverseMessages(self)
        self._session = session
        self._headers = headers

    def _sign(self, url: str, body: bytes) -> dict[str, str]:
        credentials = self._session.get_credentials()
        if credentials is None:
            raise RuntimeError("Could not resolve AWS credentials for the Converse provider")
        headers = {
            "content-type": "application/json",
            "accept": "application/vnd.amazon.eventstream",
            **self._headers,
        }
        request = AWSRequest(method="POST", url=url, data=body, headers=headers)
        SigV4Auth(credentials, "bedrock", self.region).add_auth(request)
        return dict(request.headers.items())

    async def signed_request(self, model: str, body: bytes) -> httpx2.Request:
        url = f"https://bedrock-runtime.{self.region}.amazonaws.com/model/{quote(model, safe='')}/converse-stream"
        headers = await asyncio.to_thread(self._sign, url, body)
        return self.http.build_request("POST", url, content=body, headers=headers)
