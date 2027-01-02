"""Deterministic test environment. Never use real provider credentials."""
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

# Settings is instantiated at import time. Override local and CI secrets
# before importing any app module. This affects only the pytest process.
os.environ.update({
    "NEXUS_PUBLIC_DEMO": "false",
    "GEMINI_API_KEY": "test-only-gemini-key",
    "GROQ_API_KEY": "test-only-groq-key",
    "DB_PASSWORD": "test-only-password",
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "1",
    "DB_NAME": "nexusllm_test",
    "DB_USER": "nexusllm_test",
    "REDIS_URL": "redis://127.0.0.1:1/0",
})

import asyncpg
import httpx
from redis.asyncio import Redis

from app.api import chat as chat_module
from app.core.config import settings
from app.schemas.chat import GatewayRequest
from app.services import cache as cache_module
from app.services import rate_limiter as rate_module
from app.services.circuit_breaker import circuit_breaker_service
from app.services.gateway import gateway_service
from app.services.metrics import metrics_service
from tests.automated.helpers import response_for


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch):
    """Restore mutable singletons and config between individual tests."""
    defaults = {
        "CIRCUIT_FAILURE_THRESHOLD": 3,
        "CIRCUIT_RECOVERY_TIMEOUT": 30.0,
        "MAX_RETRIES": 1,
        "RETRY_BASE_DELAY": 0.0,
        "PROVIDER_ATTEMPT_TIMEOUT": 0.5,
        "GATEWAY_TIMEOUT": 5.0,
        "CACHE_ENABLED": True,
        "CACHE_TTL": 300,
        "RATE_LIMIT_ENABLED": True,
        "RATE_LIMIT_REQUESTS": 10,
        "RATE_LIMIT_WINDOW": 60,
    }
    for name, value in defaults.items():
        monkeypatch.setattr(settings, name, value)

    monkeypatch.setattr(metrics_service, "metrics", {})
    monkeypatch.setattr(circuit_breaker_service, "breakers", {})
    for name in ("hits", "misses", "bypasses"):
        monkeypatch.setattr(cache_module.cache_service, name, 0)
    for name in ("allowed_requests", "blocked_requests", "redis_errors"):
        monkeypatch.setattr(rate_module.rate_limiter, name, 0)


@pytest.fixture(autouse=True)
def no_external_io(monkeypatch):
    """Fail a test if it accidentally attempts HTTP, Redis or Postgres I/O."""

    async def blocked_async(*args, **kwargs):
        pytest.fail("Unexpected external network access in an automated test")

    def blocked_sync(*args, **kwargs):
        pytest.fail("Unexpected external network access in an automated test")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", blocked_async)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", blocked_sync)
    monkeypatch.setattr(Redis, "execute_command", blocked_async)
    monkeypatch.setattr(asyncpg, "connect", blocked_async)


@pytest.fixture
def chat_request():
    return GatewayRequest(prompt="Explain binary search.", provider="gemini")


@pytest.fixture
def fake_gateway(monkeypatch):
    gemini = SimpleNamespace(
        generate=AsyncMock(side_effect=lambda _: response_for("gemini"))
    )
    groq = SimpleNamespace(
        generate=AsyncMock(side_effect=lambda _: response_for("groq"))
    )
    monkeypatch.setattr(
        gateway_service, "providers", {"gemini": gemini, "groq": groq}
    )
    return SimpleNamespace(service=gateway_service, gemini=gemini, groq=groq)


@pytest.fixture
def fake_redis(monkeypatch):
    """Mock the Redis client, not the cache/rate-limiter service."""
    redis = SimpleNamespace(
        get=AsyncMock(return_value=None),
        set=AsyncMock(return_value=True),
        eval=AsyncMock(return_value=[1, 60]),
    )
    monkeypatch.setattr(cache_module, "redis_client", redis)
    monkeypatch.setattr(rate_module, "redis_client", redis)
    return redis


@pytest.fixture
def fake_logger(monkeypatch):
    log_request = AsyncMock(return_value=True)
    monkeypatch.setattr(chat_module.request_logger, "log_request", log_request)
    return log_request


@pytest.fixture
async def api_client(fake_gateway, fake_redis, fake_logger):
    """In-process HTTP requests to the real chat router (no server/lifespan)."""
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(chat_module.router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        yield client
