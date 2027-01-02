"""ASGI streaming response with a disconnect listener and one usage record."""
import asyncio
import json
import logging
import time
from uuid import uuid4

import anyio
import httpx
from fastapi import HTTPException, Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.observability import cache_decision, complete, first_text, set_mode, stage
from app.core.exceptions import AllProvidersFailedError, InvalidProviderResponseError, ProviderContentRejectedError
from app.services.cache import cache_service
from app.services.rate_limiter import rate_limiter
from app.services.request_logger import request_logger
from app.services.streaming import StreamState, generate_stream
from app.services.tenant_access import check_tenant_limit
from app.services.tenant_usage import log_tenant_request

logger = logging.getLogger(__name__)


def sse(value):
    data = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return ("data: " + data + "\n\n").encode("utf-8")


def error_details(status):
    kind, code, message = {
        429: ("rate_limit_error", "rate_limit_exceeded", "Rate limit exceeded"),
        502: ("server_error", "upstream_error", "Provider stream failed"),
        503: ("server_error", "service_unavailable", "Gateway service unavailable"),
        504: ("server_error", "gateway_timeout", "Gateway stream timed out"),
    }.get(status, ("server_error", "request_failed", "Gateway stream failed"))
    return {"error": {"message": message, "type": kind, "param": None, "code": code}}


def classify(exc):
    if isinstance(exc, AllProvidersFailedError):
        return 503, "AllProvidersFailed"
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return 504, "GatewayTimeout"
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 503:
        return 503, "ProviderHTTP503"
    if isinstance(exc, (httpx.HTTPError, InvalidProviderResponseError, ProviderContentRejectedError)):
        return 502, type(exc).__name__
    return 500, "InternalServerError"


async def record(request, tenant, state, status, error):
    latency = round((time.perf_counter() - state.started) * 1000, 2)
    response = state.response
    if response is not None and status != 200:
        # Retain routing identity but never charge estimated final usage for
        # incomplete output. Upstream billing of partial work may still occur.
        response = response.model_copy(update={
            "content": "", "input_tokens": None, "output_tokens": None, "total_tokens": None,
            "latency_ms": latency, "gateway_latency_ms": latency,
        })
    complete(status, response)
    with stage("usage.persist"):
        if tenant is not None:
            await log_tenant_request(tenant, request.provider, status, latency, response, error)
        else:
            await request_logger.log_request(
                requested_provider=request.provider, status_code=status,
                gateway_latency_ms=latency, response=response, error_type=error,
                attempted_providers=state.attempted,
            )


async def start_stream(body, request: Request, tenant=None, *, compatibility=False, include_usage=False):
    state = StreamState()
    set_mode("stream")
    try:
        with stage("quota.check"):
            if tenant is None:
                await rate_limiter.check_limit(request)
                cache_service.record_bypass()
            else:
                await check_tenant_limit(tenant)
        cache_decision("bypass")
    except HTTPException as exc:
        await record(body, tenant, state, exc.status_code,
                     "RateLimitExceeded" if exc.status_code == 429 else "RateLimiterUnavailable")
        raise
    return NativeStreamResponse(body, tenant, state, compatibility, include_usage)


class ClientDisconnected(Exception):
    pass


class NativeStreamResponse(Response):
    """Delay HTTP headers until first text; own all upstream I/O in the ASGI call.

    Monitor disconnects even during the first-token wait, independently of ASGI
    spec version. No provider socket is opened in the route handler.
    """
    media_type = "text/event-stream"

    def __init__(self, request, tenant, state, compatibility, include_usage):
        super().__init__(headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        del self.headers["content-length"]
        self.request_body = request
        self.tenant = tenant
        self.state = state
        self.compatibility = compatibility
        self.include_usage = include_usage
        self.completion_id = f"chatcmpl-{uuid4().hex}"
        self.created = int(time.time())

    def chunk(self, delta, finish=None, usage=None, *, usage_only=False):
        result = self.state.response
        frame = {
            "id": self.completion_id, "object": "chat.completion.chunk",
            "created": self.created, "model": result.model,
            "choices": [] if usage_only else [{"index": 0, "delta": delta, "finish_reason": finish, "logprobs": None}],
        }
        if self.include_usage:
            frame["usage"] = usage
        return frame

    async def __call__(self, scope, receive, send):
        async with anyio.create_task_group() as group:
            async def listen():
                while True:
                    if (await receive())["type"] == "http.disconnect":
                        group.cancel_scope.cancel()
                        return

            async def produce():
                try:
                    await self.produce(scope, receive, send)
                finally:
                    group.cancel_scope.cancel()

            group.start_soon(listen)
            await produce()

    async def produce(self, scope, receive, send):
        raw_send = send

        async def send(message):
            try:
                # Avoid an indefinitely backpressured client tying up a socket.
                async with asyncio.timeout(settings.REQUEST_TIMEOUT):
                    await raw_send(message)
            except (OSError, TimeoutError):
                raise ClientDisconnected from None

        source = generate_stream(self.request_body, self.state)
        opened = False
        status, error = 499, "ClientDisconnected"

        async def emit(value):
            await send({"type": "http.response.body", "body": sse(value), "more_body": True})

        try:
            async for text in source:
                if not opened:
                    result = self.state.response
                    first_text(result.provider, self.state.ttft_ms)
                    self.headers["X-Nexus-Provider"] = result.provider
                    self.headers["X-Nexus-Fallback"] = str(result.fallback_used).lower()
                    self.headers["X-Nexus-TTFT-Ms"] = str(self.state.ttft_ms)
                    await send({"type": "http.response.start", "status": 200, "headers": self.raw_headers})
                    opened = True
                    if self.compatibility:
                        await emit(self.chunk({"role": "assistant"}))
                    else:
                        await emit({"type": "start", "provider": result.provider, "model": result.model,
                                    "fallback_used": result.fallback_used, "ttft_ms": self.state.ttft_ms})
                await emit(self.chunk({"content": text}) if self.compatibility else {"type": "delta", "text": text})
            result = self.state.response
            if self.compatibility:
                await emit(self.chunk({}, result.finish_reason))
                if self.include_usage:
                    usage = None
                    if all(v is not None for v in (result.input_tokens, result.output_tokens, result.total_tokens)):
                        usage = {"prompt_tokens": result.input_tokens, "completion_tokens": result.output_tokens, "total_tokens": result.total_tokens}
                    await emit(self.chunk({}, usage=usage, usage_only=True))
                await emit("[DONE]")
            else:
                await emit({"type": "done", "response": result.model_dump(exclude={"content"}), "ttft_ms": self.state.ttft_ms})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            status, error = 200, None
        except (asyncio.CancelledError, ClientDisconnected):
            # Disconnect is not a provider outage and must not open its circuit.
            pass
        except Exception as exc:
            status, error = classify(exc)
            logger.warning("Stream failed: %s", error)
            detail = error_details(status)
            try:
                if opened:
                    await emit(detail if self.compatibility else {"type": "error", "status": status, "message": detail["error"]["message"]})
                    await send({"type": "http.response.body", "body": b"", "more_body": False})
                else:
                    response = JSONResponse(
                        status_code=status, content=detail if self.compatibility else {"detail": detail["error"]["message"]},
                        headers={"Cache-Control": "no-store"},
                    )
                    await response(scope, receive, send)
            except ClientDisconnected:
                pass
        finally:
            with anyio.CancelScope(shield=True):
                await source.aclose()
                await record(self.request_body, self.tenant, self.state, status, error)
