"""Streaming contract, transport framing, resilience and disconnect tests."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.api import streaming as api
from app.core.config import settings
from app.core.exceptions import InvalidProviderResponseError, ProviderContentRejectedError
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.streaming import Delta
from app.schemas.chat import GatewayRequest
from app.services.circuit_breaker import circuit_breaker_service, CircuitState
from app.services.metrics import metrics_service
from tests.automated.helpers import http_error
from tests.automated.test_openai_compat import BODY, COMPLETIONS, MESSAGES
from tests.automated.test_tenant_access import system, create, issue, bearer, USAGE, ADMIN, ROOT

STREAM = {**BODY, "stream": True, "stream_options": {"include_usage": True}}


class Bytes(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk

    async def aclose(self):
        self.closed = True


def frame(value):
    return ("data: " + (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)) + "\r\n\r\n").encode()


def install(monkeypatch, chunks, content_type="text/event-stream", status=200):
    payloads = []
    stream = Bytes(chunks)
    client_type = httpx.AsyncClient

    def handle(request):
        payloads.append(request)
        return httpx.Response(status, headers={"Content-Type": content_type}, stream=stream)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(
        transport=httpx.MockTransport(handle), **kwargs))
    return payloads, stream


GEMINI = [
    {"candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}, {"text": "Hello "} ]}}]},
    {"candidates": [{"content": {"parts": [{"text": "世界"}]}, "finishReason": "STOP"}],
     "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 2, "totalTokenCount": 6}},
]
GROQ = [
    {"choices": [{"delta": {"role": "assistant", "reasoning": "hidden"}, "finish_reason": None}]},
    {"choices": [{"delta": {"content": "Hello "}}]},
    {"choices": [{"delta": {"content": "世界"}, "finish_reason": "length"}]},
    {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}},
    "[DONE]",
]


@pytest.mark.parametrize("provider,events,reason", [(GeminiProvider(), GEMINI, "stop"), (GroqProvider(), GROQ, "length")])
async def test_native_sse_transport(monkeypatch, provider, events, reason):
    # Every byte has its own network chunk, including split UTF-8 and CRLF.
    raw = b": heartbeat\r\n\r\n" + b"".join(map(frame, events))
    reqs, stream = install(monkeypatch, [bytes([b]) for b in raw])
    from app.schemas.openai_compat import CompletionRequest
    deltas = [d async for d in provider.stream(CompletionRequest(**STREAM).to_gateway())]
    assert [d.text for d in deltas[:-1]] == ["Hello ", "世界"]
    assert deltas[-1].finish == reason and deltas[-1].usage == (4, 2, 6)
    assert stream.closed
    payload = json.loads(reqs[0].content)
    if provider.name == "gemini":
        assert reqs[0].url.path.endswith(":streamGenerateContent") and reqs[0].url.params["alt"] == "sse"
        assert payload["systemInstruction"]["parts"] == [{"text": "Answer briefly."}]
        assert [m["role"] for m in payload["contents"]] == ["user", "model", "user"]
    else:
        assert payload["stream"] and payload["stream_options"]["include_usage"]
        assert payload["messages"] == MESSAGES


@pytest.mark.parametrize("provider,events,error", [
    (GeminiProvider(), [{"promptFeedback": {"blockReason": "SAFETY"}}], ProviderContentRejectedError),
    (GeminiProvider(), [{"candidates": [{"finishReason": "RECITATION"}]}], ProviderContentRejectedError),
    (GeminiProvider(), [{"candidates": [{"content":{"parts":[{"text":"x"}]}}]}], InvalidProviderResponseError),
    (GeminiProvider(), [{"candidates":[{"finishReason":"OTHER"}]}], InvalidProviderResponseError),
    (GeminiProvider(), [{"candidates":[{"content":{"parts":"wrong"}}]}], InvalidProviderResponseError),
    (GeminiProvider(), [{"candidates":[{"content":{"parts":[{"text":1}]}}]}], InvalidProviderResponseError),
    (GroqProvider(), [{"choices":[{"delta":{"refusal":"no"}}]}], ProviderContentRejectedError),
    (GroqProvider(), [{"choices":[{"finish_reason":"tool_calls"}]}], InvalidProviderResponseError),
    (GroqProvider(), [{"choices":[{"delta":{"content":5}}]}], InvalidProviderResponseError),
    (GroqProvider(), GROQ[:-1], InvalidProviderResponseError),
    (GroqProvider(), [{"error":{"message":"private"}}], ProviderContentRejectedError),
    (GroqProvider(), ["not-json"], InvalidProviderResponseError),
    (GroqProvider(), [{"choices":[{},{}]}], InvalidProviderResponseError),
    (GroqProvider(), [{"choices":[{"finish_reason":"stop"}]}, {"choices":[{"delta":{"content":"late"}}]}, "[DONE]"], InvalidProviderResponseError),
])
async def test_reject_malformed_or_filtered(monkeypatch, provider, events, error):
    _, stream = install(monkeypatch, list(map(frame, events)))
    with pytest.raises(error):
        async for _ in provider.stream(GatewayRequest(prompt="test")):
            pass
    assert stream.closed


@pytest.mark.parametrize("chunks,content_type,status,error", [
    ([b"data: {}"], "text/event-stream", 200, InvalidProviderResponseError),
    ([b"data: "+b"x"*1_000_001+b"\n\n"], "text/event-stream", 200, InvalidProviderResponseError),
    ([b"{}"], "application/json", 200, InvalidProviderResponseError),
    ([], "text/event-stream", 503, httpx.HTTPStatusError),
])
async def test_upstream_transport_error(monkeypatch, chunks, content_type, status, error):
    _, stream = install(monkeypatch, chunks, content_type, status)
    with pytest.raises(error):
        async for _ in GroqProvider().stream(GatewayRequest(prompt="test")):
            pass
    assert stream.closed


def set_stream(provider, name, *, before=None, after=None, usage=(4,2,6), calls=None):
    async def stream(_):
        if calls is not None:
            calls.append(name)
        if before:
            raise before
        yield Delta(name+"-model", "Hello ")
        if after:
            raise after
        yield Delta(name+"-model", "world")
        yield Delta(name+"-model", finish="stop", usage=usage)
    provider.stream = stream


def frames(response):
    return [json.loads(line[6:]) if line[6:] != "[DONE]" else "[DONE]"
            for line in response.text.splitlines() if line.startswith("data: ")]


async def test_sdk_stream_quota_usage_fallback_and_auth(system):
    client, _, gateway, redis, demo_log, cache = system
    tenant = await create(client, rpm=1)
    key = await issue(client, tenant)
    headers = bearer(key["token"])
    calls = []
    set_stream(gateway.gemini, "gemini", before=http_error(429), calls=calls)
    set_stream(gateway.groq, "groq", calls=calls)
    unauthorized = await client.post(COMPLETIONS, json=STREAM)
    assert unauthorized.status_code == 401
    result = await client.post(COMPLETIONS, json=STREAM, headers=headers)
    assert result.status_code == 200 and result.headers["x-nexus-provider"] == "groq"
    assert result.headers["x-nexus-fallback"] == "true" and float(result.headers["x-nexus-ttft-ms"]) >= 0
    data = frames(result)
    assert data[0]["choices"][0]["delta"]["role"] == "assistant"
    assert "".join(x["choices"][0]["delta"].get("content","") for x in data[:-2]) == "Hello world"
    assert data[-3]["choices"][0]["finish_reason"] == "stop"
    assert data[-2]["usage"]["total_tokens"] == 6 and data[-2]["choices"] == []
    assert data[-1] == "[DONE]"
    assert len({x["id"] for x in data[:-1]}) == 1
    assert calls == ["gemini", "groq"]
    assert demo_log.await_count == 0 and redis.get.await_count == 0 and not cache
    blocked = await client.post(COMPLETIONS, json=STREAM, headers=headers)
    assert blocked.status_code == 429
    usage = (await client.get(USAGE, headers=headers)).json()
    assert usage["requests"] == 2 and usage["successful"] == 1 and usage["rate_limited"] == 1
    assert usage["reported_tokens"] == 6 and usage["fallbacks"] == 1
    await client.post(f"{ROOT}/{tenant}/keys/{key['key']['id']}/revoke", headers=ADMIN)
    assert (await client.post(COMPLETIONS, json=STREAM, headers=headers)).status_code == 401


@pytest.mark.parametrize("error,status", [(http_error(503),503), (InvalidProviderResponseError("private"),502),
                                          (TimeoutError(),504), (RuntimeError("secret"),500)])
async def test_midstream_failure_never_falls_back(system, error, status):
    client, _, gateway, *_ = system
    calls = []
    set_stream(gateway.gemini, "gemini", after=error, calls=calls)
    set_stream(gateway.groq, "groq", calls=calls)
    headers = bearer((await issue(client, await create(client)))["token"])
    result = await client.post(COMPLETIONS, headers=headers, json=STREAM)
    assert result.status_code == 200
    data = frames(result)
    assert data[-1]["error"] and "[DONE]" not in data
    assert "private" not in result.text and "secret" not in result.text
    assert calls == ["gemini"]
    usage = (await client.get(USAGE, headers=headers)).json()
    assert usage["successful"] == 0 and usage["failed"] == 1 and usage["reported_tokens"] == 0


@pytest.mark.parametrize("error,status", [(ProviderContentRejectedError("private"),502), (http_error(400),502), (http_error(503),503)])
async def test_pretext_failure_http(system, error, status):
    client, _, gateway, *_ = system
    set_stream(gateway.gemini, "gemini", before=error)
    set_stream(gateway.groq, "groq", before=error)
    headers = bearer((await issue(client, await create(client)))["token"])
    result = await client.post(COMPLETIONS, headers=headers, json=STREAM)
    assert result.status_code == status and result.json()["error"]
    assert "private" not in result.text


async def test_demo_stream(api_client, fake_gateway, fake_redis, fake_logger):
    set_stream(fake_gateway.gemini, "gemini")
    response = await api_client.post("/api/v1/chat/stream", json={"prompt":"test","provider":"gemini"})
    data = frames(response)
    assert response.status_code == 200 and data[0]["type"] == "start"
    assert data[0]["ttft_ms"] >= 0
    assert data[1:3] == [{"type":"delta","text":"Hello "},{"type":"delta","text":"world"}]
    assert data[-1]["type"] == "done" and "content" not in data[-1]["response"]
    assert fake_logger.await_count == 1 and fake_redis.eval.await_count == 1
    assert (await api_client.post("/api/v1/chat/stream",json={"prompt":"test","use_cache":True})).status_code == 400


async def test_demo_error(api_client, fake_gateway, fake_logger):
    set_stream(fake_gateway.gemini, "gemini", after=TimeoutError())
    response = await api_client.post("/api/v1/chat/stream", json={"prompt":"test","provider":"gemini"})
    assert frames(response)[-1]["status"] == 504
    assert fake_logger.await_args.kwargs["status_code"] == 504


@pytest.mark.parametrize("after_text", [False, True])
async def test_real_asgi_disconnect_releases_probe_and_upstream(fake_gateway, monkeypatch, after_text):
    started, closed = asyncio.Event(), asyncio.Event()
    breaker = circuit_breaker_service.get_breaker("gemini")
    breaker.state = CircuitState.HALF_OPEN

    async def stream(_):
        try:
            if after_text:
                yield Delta("test", "partial")
            started.set()
            await asyncio.sleep(10)
        finally:
            closed.set()

    fake_gateway.gemini.stream = stream
    log = AsyncMock(return_value=True)
    monkeypatch.setattr(api.request_logger, "log_request", log)
    response = api.NativeStreamResponse(GatewayRequest(prompt="test",provider="gemini"),
                                       None, api.StreamState(), False, False)
    sent = []

    async def receive():
        await started.wait()
        return {"type":"http.disconnect"}

    async def send(message):
        sent.append(message)

    await asyncio.wait_for(response({}, receive, send), 1)
    assert closed.is_set() and not breaker.probe_in_progress and breaker.state == CircuitState.HALF_OPEN
    assert metrics_service.get_metrics("gemini").failed_requests == 0
    assert log.await_count == 1 and log.await_args.kwargs["status_code"] == 499
    assert bool(sent) == after_text


async def test_pretext_timeout_falls_back(fake_gateway, monkeypatch, api_client):
    monkeypatch.setattr(settings, "PROVIDER_ATTEMPT_TIMEOUT", 0.01)
    async def hang(_):
        await asyncio.sleep(1)
        yield Delta("test", "late")
    fake_gateway.gemini.stream = hang
    set_stream(fake_gateway.groq, "groq")
    result = await api_client.post("/api/v1/chat/stream", json={"prompt":"test","provider":"gemini"})
    assert result.headers["x-nexus-provider"] == "groq"


async def test_missing_usage_sdk(system):
    import httpx2
    from openai import AsyncOpenAI
    client, _, gateway, *_ = system
    set_stream(gateway.gemini, "gemini", usage=(None,None,None))
    key = await issue(client, await create(client))

    async def route(request):
        result = await client.request(request.method, str(request.url), headers=dict(request.headers), content=await request.aread())
        return httpx2.Response(result.status_code, headers=dict(result.headers), content=result.content)

    async with AsyncOpenAI(api_key=key["token"], base_url="http://test/v1", max_retries=0,
                           http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(route)),
                           _strict_response_validation=True) as sdk:
        stream = await sdk.chat.completions.create(model="nexus-gemini", messages=MESSAGES,
                                                  stream=True, stream_options={"include_usage":True})
        async with stream:
            chunks = [chunk async for chunk in stream]
        assert "".join(c.choices[0].delta.content or "" for c in chunks if c.choices) == "Hello world"
        assert chunks[-2].choices[0].finish_reason == "stop"
        assert not chunks[-1].choices and chunks[-1].usage is None


async def test_retry_before_text_and_skip_open_circuit(api_client, fake_gateway):
    calls = []
    async def flaky(_):
        calls.append("gemini")
        if len(calls) == 1:
            raise http_error(503)
        yield Delta("gemini-model", "ok")
        yield Delta("gemini-model", finish="stop")
    fake_gateway.gemini.stream = flaky
    set_stream(fake_gateway.groq, "groq", calls=calls)
    response = await api_client.post("/api/v1/chat/stream", json={"prompt":"test","provider":"gemini"})
    assert frames(response)[-1]["response"]["retry_count"] == 1
    assert calls == ["gemini", "gemini"]
    circuit_breaker_service.get_breaker("gemini").open_circuit()
    response = await api_client.post("/api/v1/chat/stream", json={"prompt":"test","provider":"gemini"})
    assert frames(response)[-1]["response"]["skipped_providers"] == ["gemini"]
    assert calls[-1] == "groq"


async def test_stream_total_deadline(api_client, fake_gateway, monkeypatch, fake_logger):
    monkeypatch.setattr(settings, "STREAM_TIMEOUT", 0.05)
    closed = asyncio.Event()
    async def stall(_):
        try:
            yield Delta("gemini-model", "partial")
            await asyncio.sleep(1)
        finally:
            closed.set()
    fake_gateway.gemini.stream = stall
    response = await api_client.post("/api/v1/chat/stream", json={"prompt":"test","provider":"gemini"})
    assert frames(response)[-1]["status"] == 504
    assert closed.is_set() and fake_logger.await_args.kwargs["status_code"] == 504


async def test_tenant_stream_redis_outage(system):
    from redis.exceptions import RedisError
    client, _, gateway, redis, *_ = system
    key = await issue(client, await create(client))
    calls = []
    set_stream(gateway.gemini, "gemini", calls=calls)
    redis.eval.side_effect = RedisError("unavailable")
    response = await client.post(COMPLETIONS, json=STREAM, headers=bearer(key["token"]))
    assert response.status_code == 503 and not calls


async def test_sdk_stream_error_propagates(system):
    import httpx2
    from openai import AsyncOpenAI, APIError
    client, _, gateway, *_ = system
    set_stream(gateway.gemini, "gemini", after=http_error(503))
    key = await issue(client, await create(client))

    async def route(request):
        result = await client.request(request.method, str(request.url), headers=dict(request.headers), content=await request.aread())
        return httpx2.Response(result.status_code, headers=dict(result.headers), content=result.content)

    async with AsyncOpenAI(api_key=key["token"], base_url="http://test/v1", max_retries=0,
                           http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(route))) as sdk:
        stream = await sdk.chat.completions.create(model="nexus-gemini", messages=MESSAGES, stream=True)
        received = []
        with pytest.raises(APIError):
            async with stream:
                async for chunk in stream:
                    received.append(chunk)
        assert received[-1].choices[0].delta.content == "Hello "
