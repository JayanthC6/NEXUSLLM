from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings


router = APIRouter(prefix="/api/v1", tags=["Settings"])


class CacheConfiguration(BaseModel):
    enabled: bool
    ttl_seconds: int


class RateLimitConfiguration(BaseModel):
    enabled: bool
    max_requests: int
    window_seconds: int


class RetryConfiguration(BaseModel):
    max_retries: int
    base_delay_seconds: float


class CircuitConfiguration(BaseModel):
    failure_threshold: int
    recovery_timeout_seconds: float


class TimeoutConfiguration(BaseModel):
    request_timeout_seconds: float
    provider_attempt_timeout_seconds: float
    gateway_timeout_seconds: float


class PublicSettingsResponse(BaseModel):
    app_name: str
    app_version: str
    providers: dict[str, str]
    cache: CacheConfiguration
    rate_limiting: RateLimitConfiguration
    retry: RetryConfiguration
    circuit_breaker: CircuitConfiguration
    timeouts: TimeoutConfiguration


@router.get("/settings", response_model=PublicSettingsResponse)
async def get_settings() -> PublicSettingsResponse:

    return PublicSettingsResponse(
        app_name=settings.APP_NAME,
        app_version=settings.APP_VERSION,

        providers={
            "gemini": settings.GEMINI_MODEL,
            "groq": settings.GROQ_MODEL
        },

        cache=CacheConfiguration(
            enabled=settings.CACHE_ENABLED,
            ttl_seconds=settings.CACHE_TTL
        ),

        rate_limiting=RateLimitConfiguration(
            enabled=settings.RATE_LIMIT_ENABLED,
            max_requests=settings.RATE_LIMIT_REQUESTS,
            window_seconds=settings.RATE_LIMIT_WINDOW
        ),

        retry=RetryConfiguration(
            max_retries=settings.MAX_RETRIES,
            base_delay_seconds=settings.RETRY_BASE_DELAY
        ),

        circuit_breaker=CircuitConfiguration(
            failure_threshold=settings.CIRCUIT_FAILURE_THRESHOLD,
            recovery_timeout_seconds=settings.CIRCUIT_RECOVERY_TIMEOUT
        ),

        timeouts=TimeoutConfiguration(
            request_timeout_seconds=settings.REQUEST_TIMEOUT,
            provider_attempt_timeout_seconds=settings.PROVIDER_ATTEMPT_TIMEOUT,
            gateway_timeout_seconds=settings.GATEWAY_TIMEOUT
        )
    )