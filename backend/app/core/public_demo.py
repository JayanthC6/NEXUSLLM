"""Opt-in, shared public console admission limits.

Tenant APIs retain their independent authentication and quota. This module
does not create a monetary spending cap or a production abuse-prevention system.
"""
import asyncio
import hashlib
import re

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis_client import redis_client
from app.schemas.chat import GatewayRequest

CHAT_PATHS = {"/api/v1/chat", "/api/v1/chat/stream"}
MAX_BODY_BYTES = 32768

# Exact public surfaces. Everything else retains the hosted Basic-auth gate.
PUBLIC_GET = {
    "/", "/playground", "/providers", "/monitoring", "/requests",
    "/costs", "/api-keys", "/settings", "/docs",
    "/gateway/", "/gateway/health", "/gateway/docs",
    "/gateway/openapi.json", "/gateway/redoc",
    *{"/gateway/api/v1/" + path for path in (
        "providers", "metrics", "circuits", "settings",
        "analytics/overview", "analytics/providers", "analytics/requests",
        "analytics/timeseries", "analytics/costs",
    )},
}
ADMIN_ROOT = "/gateway/api/v1/admin/tenants"
UUID = r"[0-9a-fA-F-]{36}"
ADMIN_GET = re.compile(rf"{ADMIN_ROOT}(?:/{UUID}/(?:keys|usage))?")
ADMIN_POST = re.compile(rf"{ADMIN_ROOT}(?:/{UUID}/(?:settings|keys|keys/{UUID}/revoke))?")


def public_surface(method: str, path: str) -> bool:
    if method in {"GET", "HEAD"} and (path in PUBLIC_GET or path.startswith("/assets/")):
        return True
    if method == "POST" and path in {"/gateway" + p for p in CHAT_PATHS}:
        return True
    # Every matching endpoint is guarded by the existing require_admin
    # dependency (not the public demo quota). Do not expose new admin routes by default.
    return bool(
        (method == "GET" and ADMIN_GET.fullmatch(path))
        or (method == "POST" and ADMIN_POST.fullmatch(path))
    )


def demo_limits() -> dict | None:
    if not settings.NEXUS_PUBLIC_DEMO:
        return None
    return {
        "max_prompt_chars": settings.DEMO_MAX_PROMPT_CHARS,
        "max_tokens": settings.DEMO_MAX_TOKENS,
        "requests_per_24h": settings.DEMO_DAILY_REQUESTS,
        "requests_per_minute": settings.DEMO_MINUTE_REQUESTS,
        "client_requests_per_minute": settings.DEMO_CLIENT_MINUTE_REQUESTS,
    }


# Reserve all three fixed-window slots atomically, only if every cap permits.
# Same hash tag keeps keys in one Redis Cluster slot. Counters survive app restarts.
RESERVE = """
local wait = 0
for i = 1, #KEYS do
    local current = tonumber(redis.call('GET', KEYS[i]) or '0')
    local ttl = redis.call('TTL', KEYS[i])
    if current >= tonumber(ARGV[2*i-1]) then
        if ttl < 0 then
            ttl = tonumber(ARGV[2*i])
            redis.call('EXPIRE', KEYS[i], ttl)
        end
        wait = math.max(wait, math.max(1, ttl))
    end
end
if wait > 0 then return wait end
for i = 1, #KEYS do
    local count = redis.call('INCR', KEYS[i])
    if count == 1 or redis.call('TTL', KEYS[i]) < 0 then
        redis.call('EXPIRE', KEYS[i], ARGV[2*i])
    end
end
return 0
"""


async def enforce_public_demo(body: GatewayRequest, request: Request) -> None:
    limits = demo_limits()
    if limits is None:
        return
    if len(body.prompt) > limits["max_prompt_chars"]:
        raise HTTPException(422, f"Public demo prompts are limited to {limits['max_prompt_chars']} characters.")
    if body.max_tokens > limits["max_tokens"]:
        raise HTTPException(422, f"Public demo responses are limited to {limits['max_tokens']} requested tokens.")
    # Never use a caller-supplied IP header; use the ASGI server's client address.
    client = request.client.host if request.client else "unknown"
    digest = hashlib.sha256(client.encode()).hexdigest()
    prefix = "nexusllm:{public-demo}:v1:"
    try:
        async with asyncio.timeout(3):
            wait = int(await redis_client.eval(
                RESERVE, 3, prefix + "day", prefix + "minute", prefix + "client:" + digest,
                limits["requests_per_24h"], 86400,
                limits["requests_per_minute"], 60,
                limits["client_requests_per_minute"], 60,
            ))
        if wait < 0:
            raise ValueError("Invalid admission result")
    except (RedisError, TimeoutError, OSError, ValueError, TypeError):
        raise HTTPException(503, "Public demo quota unavailable. Please try later.") from None
    if wait:
        raise HTTPException(
            429, f"Public demo request limit reached. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )


class PublicDemoBodyLimit:
    """Bound the anonymous chat body before FastAPI parses JSON.

    Replay the bounded body once, then forward the real receive channel so
    streaming disconnect detection still works. Do not touch other routes.
    """
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        root = scope.get("root_path", "")
        if root and path.startswith(root + "/"):
            path = path[len(root):]
        if (not settings.NEXUS_PUBLIC_DEMO or scope["type"] != "http"
                or scope.get("method") != "POST" or path not in CHAT_PATHS):
            return await self.app(scope, receive, send)

        too_large = JSONResponse(
            {"detail": "Public demo request body exceeds 32 KiB."}, status_code=413
        )
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return await too_large(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        replay = True

        async def limited_receive():
            nonlocal replay
            if replay:
                replay = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        return await self.app(scope, limited_receive, send)
