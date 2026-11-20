import json
from collections.abc import AsyncIterator
from types import TracebackType
from typing import Any

import httpx2
from anthropic import APIConnectionError
from anthropic.types import Message

from hypergolic.gemini.wire import Accumulator, request_body, status_error, stream_error


class GeminiStream:
    def __init__(self, http: httpx2.AsyncClient, kwargs: dict[str, Any]):
        self._http = http
        self._model = kwargs["model"]
        self._body = request_body(**kwargs)
        self._response: httpx2.Response | None = None
        self._acc: Accumulator | None = None

    async def __aenter__(self) -> "GeminiStream":
        request = self._http.build_request("POST", "interactions", json=self._body)
        try:
            response = await self._http.send(request, stream=True)
        except httpx2.TransportError as exc:
            raise APIConnectionError(message=f"Gemini connection error: {exc}", request=request) from exc
        if response.status_code != 200:
            await response.aread()
            await response.aclose()
            raise status_error(response)
        self._response = response
        self._acc = Accumulator(self._model, response)
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None,
    ) -> None:
        if self._response is not None:
            await self._response.aclose()

    def __aiter__(self) -> AsyncIterator[Any]:
        return self._events()

    async def _events(self) -> AsyncIterator[Any]:
        assert self._response is not None and self._acc is not None
        async for line in self._response.aiter_lines():
            if line.startswith("data:") and line != "data: [DONE]":
                for event in self._acc.feed(json.loads(line[5:])):
                    yield event

    @property
    def current_message_snapshot(self) -> Message | None:
        return self._acc.message() if self._acc else None

    async def get_final_message(self) -> Message:
        assert self._response is not None and self._acc is not None
        if self._acc.status is None:
            raise stream_error(self._response, {"code": "incomplete_stream", "message": "stream ended before completion"})
        return self._acc.message()


class GeminiMessages:
    def __init__(self, http: httpx2.AsyncClient):
        self._http = http

    def stream(self, **kwargs: Any) -> GeminiStream:
        return GeminiStream(self._http, kwargs)

    async def create(self, **kwargs: Any) -> Message:
        async with self.stream(**kwargs) as stream:
            async for _ in stream:
                pass
            return await stream.get_final_message()


class AsyncGemini:
    def __init__(self, http: httpx2.AsyncClient):
        self.messages = GeminiMessages(http)
