import pytest
from redis.exceptions import RedisError

from app.core.config import settings
from app.services.cache import CacheService
from tests.automated.helpers import response_for


def test_cache_key_is_deterministic_and_does_not_expose_prompt(chat_request):
    service = CacheService()
    key = service.generate_key(chat_request)
    assert key == service.generate_key(chat_request.model_copy())
    assert key.startswith("nexusllm:cache:v1:")
    assert len(key.rsplit(":", 1)[1]) == 64
    assert chat_request.prompt not in key


@pytest.mark.parametrize(
    "change",
    [
        {"prompt": "Different prompt"},
        {"provider": "groq"},
        {"temperature": 0.1},
        {"max_tokens": 64},
    ],
)
def test_cache_key_varies_by_request_parameters(chat_request, change):
    service = CacheService()
    assert service.generate_key(chat_request) != service.generate_key(
        chat_request.model_copy(update=change)
    )


def test_cache_key_varies_by_model(chat_request, monkeypatch):
    service = CacheService()
    original = service.generate_key(chat_request)
    monkeypatch.setattr(settings, "GEMINI_MODEL", "different-model")
    assert service.generate_key(chat_request) != original


async def test_cache_miss_returns_none(fake_redis):
    assert await CacheService().get("key") is None
    fake_redis.get.assert_awaited_once_with("key")


async def test_cache_hit_resets_provider_invocation_metadata(fake_redis):
    original = response_for(
        "gemini", retry_count=1, attempted_providers=["gemini", "gemini"]
    )
    fake_redis.get.return_value = original.model_dump_json()
    cached = await CacheService().get("key")
    assert cached.content == original.content
    assert cached.cache_hit is True
    assert cached.latency_ms == 0
    assert cached.gateway_latency_ms is None
    assert cached.attempted_providers == []
    assert cached.skipped_providers == []
    assert cached.retry_count == 0
    assert cached.fallback_used is False
    assert (cached.input_tokens, cached.output_tokens, cached.total_tokens) == (
        None, None, None
    )


async def test_cache_write_uses_configured_ttl(fake_redis):
    result = response_for()
    await CacheService().set("key", result)
    fake_redis.set.assert_awaited_once_with(
        "key", result.model_dump_json(), ex=settings.CACHE_TTL
    )


async def test_fallback_response_is_not_cached(fake_redis):
    await CacheService().set("key", response_for("groq", fallback_used=True))
    fake_redis.set.assert_not_awaited()


async def test_disabled_cache_avoids_redis_io(fake_redis, monkeypatch):
    monkeypatch.setattr(settings, "CACHE_ENABLED", False)
    service = CacheService()
    assert await service.get("key") is None
    await service.set("key", response_for())
    fake_redis.get.assert_not_awaited()
    fake_redis.set.assert_not_awaited()


async def test_cache_read_failure_degrades_to_miss(fake_redis):
    fake_redis.get.side_effect = RedisError("unavailable")
    assert await CacheService().get("key") is None


async def test_corrupt_cache_entry_degrades_to_miss(fake_redis):
    fake_redis.get.return_value = "not JSON"
    assert await CacheService().get("key") is None


async def test_cache_write_failure_does_not_raise(fake_redis):
    fake_redis.set.side_effect = RedisError("unavailable")
    await CacheService().set("key", response_for())
    fake_redis.set.assert_awaited_once()


def test_cache_hit_rate_excludes_bypasses():
    service = CacheService()
    service.record_hit()
    service.record_miss()
    service.record_bypass()
    result = service.get_metrics()
    assert result["total_cache_lookups"] == 2
    assert result["cache_bypasses"] == 1
    assert result["cache_hit_rate"] == 50
