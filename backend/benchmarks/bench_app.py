"""Local benchmark ASGI app. Never mount this in the production app."""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager

from benchmarks.common import REDIS_URL, SCENARIOS, RATE_LIMIT, payload

RUN_ID = os.environ.get("NEXUS_BENCHMARK_RUN_ID")
SCENARIO = os.environ.get("NEXUS_BENCHMARK_SCENARIO")
if not RUN_ID or SCENARIO not in SCENARIOS:
    raise RuntimeError("Start benchmarks with python -m benchmarks.run")

DELAY_MS = int(os.environ["NEXUS_BENCHMARK_DELAY_MS"])
PROFILE_ENABLED = os.environ.get("NEXUS_BENCHMARK_PROFILE") == "1"
if PROFILE_ENABLED:
    from benchmarks.profiling import AppProfiler, TimingMiddleware
    profiler = AppProfiler()
else:
    profiler = None
os.environ.update({
    "GEMINI_API_KEY": "benchmark-only", "GROQ_API_KEY": "benchmark-only",
    "GEMINI_MODEL": "benchmark-gemini", "GROQ_MODEL": "benchmark-groq",
    "DB_PASSWORD": "benchmark-only", "DB_HOST": "127.0.0.1",
    "DB_PORT": "1", "DB_NAME": "nexusllm_benchmark", "DB_USER": "benchmark",
    "REDIS_URL": REDIS_URL, "CACHE_ENABLED": "true", "CACHE_TTL": "600",
    "RATE_LIMIT_ENABLED": str(SCENARIO == "rate-limit").lower(),
    "RATE_LIMIT_REQUESTS": str(RATE_LIMIT), "RATE_LIMIT_WINDOW": "60",
    "CIRCUIT_FAILURE_THRESHOLD": "3", "CIRCUIT_RECOVERY_TIMEOUT": "3600",
    "MAX_RETRIES": "1", "RETRY_BASE_DELAY": "0.01",
    "GATEWAY_TIMEOUT": "20", "PROVIDER_ATTEMPT_TIMEOUT": "5",
    "REQUEST_TIMEOUT": "30",
})

import asyncpg
import httpx
from fastapi import FastAPI
from app.api import chat as chat_module
from app.core.redis_client import redis_client
from app.schemas.chat import GatewayRequest, ChatResponse
from app.providers.base import BaseProvider
from app.services.gateway import gateway_service
from app.services.cache import cache_service
from app.services.rate_limiter import rate_limiter
from app.services.metrics import metrics_service
from app.services.circuit_breaker import circuit_breaker_service

# Defense in depth: even an accidental real provider/DB call must fail.
async def deny_network(*args, **kwargs):
    raise RuntimeError("Real upstream HTTP/database calls are disabled in benchmarks")

httpx.AsyncHTTPTransport.handle_async_request = deny_network
asyncpg.connect = deny_network


async def discard_log(**kwargs):
    return True


chat_module.request_logger.log_request = discard_log
logging.getLogger("app.services.gateway").setLevel(logging.ERROR)
logging.getLogger("app.services.rate_limiter").setLevel(logging.ERROR)


class SimulatedProvider(BaseProvider):
    def __init__(self, name: str, fail: bool = False):
        self._name = name
        self.fail = fail
        self.attempts = 0
        self.failures = 0
        self.successes = 0

    @property
    def name(self) -> str:
        return self._name

    async def generate(self, request) -> ChatResponse:
        self.attempts += 1
        start = time.perf_counter()
        await asyncio.sleep(DELAY_MS / 1000)
        if self.fail:
            self.failures += 1
            raise httpx.ConnectError("Synthetic primary outage")
        self.successes += 1
        return synthetic_response(self.name, (time.perf_counter() - start) * 1000)

    def snapshot(self):
        return {"attempts": self.attempts, "successes": self.successes, "failures": self.failures}


def synthetic_response(name, latency):
    return ChatResponse(
        provider=name, model=f"benchmark-{name}", content="Synthetic benchmark response.",
        latency_ms=latency, input_tokens=8, output_tokens=8, total_tokens=16,
    )


providers = {
    "gemini": SimulatedProvider("gemini", fail=SCENARIO == "failover"),
    "groq": SimulatedProvider("groq"),
}
gateway_service.providers = providers


@asynccontextmanager
async def lifespan(app):
    try:
        await redis_client.ping()
        if SCENARIO == "cache-hit":
            request = GatewayRequest(**payload(RUN_ID, SCENARIO))
            key = cache_service.generate_key(request)
            await cache_service.set(key, synthetic_response("gemini", DELAY_MS))
            if await cache_service.get(key) is None:
                raise RuntimeError("Could not prewarm benchmark cache")
        if SCENARIO == "rate-limit":
            # Only the synthetic loopback-client counter in isolated Redis.
            await redis_client.delete(rate_limiter.generate_key("127.0.0.1"))
        if profiler is not None:
            profiler.start(redis_client)
        yield
    finally:
        if profiler is not None:
            await profiler.stop()
        await redis_client.aclose()


app = FastAPI(lifespan=lifespan, title="NexusLLM isolated benchmark")
if profiler is not None:
    app.add_middleware(TimingMiddleware, profiler=profiler)
if SCENARIO == "baseline":
    @app.post("/api/v1/chat", response_model=ChatResponse)
    async def direct_provider(request: GatewayRequest):
        return await providers["gemini"].generate(request)
else:
    app.include_router(chat_module.router)


@app.get("/__benchmark/ready")
async def ready():
    return {"run_id": RUN_ID, "scenario": SCENARIO}


@app.get("/__benchmark/metrics")
async def metrics():
    return {
        "providers": {name: provider.snapshot() for name, provider in providers.items()},
        "gateway": metrics_service.get_all_metrics(),
        "cache": cache_service.get_metrics(),
        "rate_limiting": rate_limiter.get_metrics(),
        "circuits": circuit_breaker_service.get_all_states(),
        "diagnostics": profiler.snapshot() if profiler is not None else None,
    }
