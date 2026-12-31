import pytest
from fastapi import HTTPException, Request
from redis.exceptions import RedisError

from app.core.config import settings
from app.services.rate_limiter import RateLimiter


def request_from(ip="192.0.2.10"):
    return Request({"type": "http", "client": (ip, 12345)})


async def test_request_at_limit_is_allowed(fake_redis):
    limiter = RateLimiter()
    fake_redis.eval.return_value = [settings.RATE_LIMIT_REQUESTS, 60]
    await limiter.check_limit(request_from())
    assert limiter.allowed_requests == 1
    fake_redis.eval.assert_awaited_once_with(
        limiter.LUA_SCRIPT, 1, limiter.generate_key("192.0.2.10"),
        settings.RATE_LIMIT_WINDOW,
    )


async def test_request_over_limit_is_rejected_with_retry_after(fake_redis):
    limiter = RateLimiter()
    fake_redis.eval.return_value = [settings.RATE_LIMIT_REQUESTS + 1, 12]
    with pytest.raises(HTTPException) as caught:
        await limiter.check_limit(request_from())
    assert caught.value.status_code == 429
    assert caught.value.headers["Retry-After"] == "12"
    assert caught.value.detail["limit"] == settings.RATE_LIMIT_REQUESTS
    assert limiter.blocked_requests == 1
    assert limiter.allowed_requests == 0


async def test_redis_failure_fails_closed(fake_redis):
    limiter = RateLimiter()
    fake_redis.eval.side_effect = RedisError("unavailable")
    with pytest.raises(HTTPException) as caught:
        await limiter.check_limit(request_from())
    assert caught.value.status_code == 503
    assert limiter.redis_errors == 1


async def test_disabled_rate_limiter_avoids_redis(fake_redis, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    await RateLimiter().check_limit(request_from())
    fake_redis.eval.assert_not_awaited()


def test_rate_limit_keys_are_deterministic_and_client_specific():
    limiter = RateLimiter()
    key = limiter.generate_key("192.0.2.10")
    assert limiter.generate_key("192.0.2.10") == key
    assert limiter.generate_key("192.0.2.11") != key
    assert "192.0.2.10" not in key
