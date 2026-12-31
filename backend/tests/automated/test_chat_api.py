import pytest
from redis.exceptions import RedisError

from app.core.exceptions import InvalidProviderResponseError
from tests.automated.helpers import http_error


PATH = "/api/v1/chat"
PAYLOAD = {"prompt": "Explain binary search", "provider": "gemini"}


async def test_successful_chat_returns_metadata_and_logs(api_client, fake_logger):
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 200
    body = result.json()
    assert body["provider"] == "gemini"
    assert body["attempted_providers"] == ["gemini"]
    assert body["fallback_used"] is False
    assert body["gateway_latency_ms"] >= 0
    assert fake_logger.await_count == 1
    assert fake_logger.await_args.kwargs["status_code"] == 200


async def test_chat_fallback_response(api_client, fake_gateway, fake_logger):
    fake_gateway.gemini.generate.side_effect = http_error(429)
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 200
    assert result.json()["provider"] == "groq"
    assert result.json()["fallback_used"] is True
    assert fake_logger.await_args.kwargs["response"].fallback_used is True


async def test_cache_hit_avoids_second_provider_call(
    api_client, fake_gateway, fake_redis, fake_logger
):
    payload = {**PAYLOAD, "use_cache": True}
    first = await api_client.post(PATH, json=payload)
    assert first.status_code == 200
    assert first.json()["cache_hit"] is False
    fake_redis.set.assert_awaited_once()
    # Simulate Redis returning the exact response stored by the first request.
    fake_redis.get.return_value = fake_redis.set.await_args.args[1]
    second = await api_client.post(PATH, json=payload)
    assert second.status_code == 200
    assert second.json()["cache_hit"] is True
    assert first.json()["content"] == second.json()["content"]
    assert second.json()["attempted_providers"] == []
    fake_gateway.gemini.generate.assert_awaited_once()
    assert fake_logger.await_count == 2
    metrics = (await api_client.get("/api/v1/metrics")).json()
    assert metrics["cache"]["cache_hits"] == 1
    assert metrics["cache"]["cache_misses"] == 1


async def test_auto_routing_bypasses_cache(api_client, fake_redis):
    result = await api_client.post(
        PATH, json={**PAYLOAD, "provider": "auto", "use_cache": True}
    )
    assert result.status_code == 200
    fake_redis.get.assert_not_awaited()
    fake_redis.set.assert_not_awaited()


async def test_cache_failure_does_not_block_chat(api_client, fake_redis):
    fake_redis.get.side_effect = RedisError("cache unavailable")
    fake_redis.set.side_effect = RedisError("cache unavailable")
    result = await api_client.post(PATH, json={**PAYLOAD, "use_cache": True})
    assert result.status_code == 200


async def test_rate_limit_blocks_before_gateway(api_client, fake_gateway, fake_redis, fake_logger):
    fake_redis.eval.return_value = [11, 17]
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 429
    assert result.headers["retry-after"] == "17"
    fake_gateway.gemini.generate.assert_not_awaited()
    fake_gateway.groq.generate.assert_not_awaited()
    assert fake_logger.await_args.kwargs["error_type"] == "RateLimitExceeded"


async def test_rate_limiter_outage_returns_503(
    api_client, fake_gateway, fake_redis, fake_logger
):
    fake_redis.eval.side_effect = RedisError("unavailable")
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 503
    assert result.json()["detail"] == "Rate limiting service unavailable"
    fake_gateway.gemini.generate.assert_not_awaited()
    assert fake_logger.await_args.kwargs["error_type"] == "RateLimiterUnavailable"


async def test_all_provider_failures_return_503_with_attempt_history(
    api_client, fake_gateway, fake_logger
):
    fake_gateway.gemini.generate.side_effect = http_error(503)
    fake_gateway.groq.generate.side_effect = http_error(503)
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 503
    expected = ["gemini", "gemini", "groq", "groq"]
    assert result.json()["detail"]["attempted_providers"] == expected
    assert fake_logger.await_args.kwargs["attempted_providers"] == expected
    assert fake_logger.await_args.kwargs["error_type"] == "AllProvidersFailed"


async def test_gateway_timeout_maps_to_504(api_client, fake_gateway, fake_logger, monkeypatch):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(fake_gateway.service, "generate", AsyncMock(side_effect=TimeoutError))
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 504
    assert fake_logger.await_args.kwargs["error_type"] == "GatewayTimeout"


async def test_provider_auth_error_maps_to_502_not_provider_credentials(
    api_client, fake_gateway, fake_logger
):
    fake_gateway.gemini.generate.side_effect = http_error(401)
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 502
    assert result.json()["detail"] == "LLM provider returned HTTP 401"
    assert fake_logger.await_args.kwargs["error_type"] == "ProviderHTTP401"


@pytest.mark.parametrize(
    "overrides",
    [
        {"prompt": ""},
        {"provider": "unknown"},
        {"temperature": 1.1},
        {"max_tokens": 0},
        {"max_tokens": 4097},
    ],
)
async def test_invalid_input_rejected_before_provider_or_redis(
    api_client, fake_gateway, fake_redis, fake_logger, overrides
):
    result = await api_client.post(PATH, json={**PAYLOAD, **overrides})
    assert result.status_code == 422
    fake_redis.eval.assert_not_awaited()
    fake_gateway.gemini.generate.assert_not_awaited()
    fake_gateway.groq.generate.assert_not_awaited()
    fake_logger.assert_not_awaited()


async def test_status_endpoints_expose_provider_and_circuit_state(api_client):
    result = await api_client.get("/api/v1/providers")
    assert result.status_code == 200
    assert set(result.json()["providers"]) == {"gemini", "groq"}
    result = await api_client.get("/api/v1/circuits")
    assert result.status_code == 200
    assert result.json()["circuits"]["gemini"]["state"] == "closed"
    assert result.json()["circuits"]["groq"]["state"] == "closed"


async def test_empty_provider_response_falls_back_through_api(api_client, fake_gateway):
    fake_gateway.gemini.generate.side_effect = InvalidProviderResponseError("empty response")
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 200
    assert result.json()["provider"] == "groq"
    assert result.json()["fallback_used"] is True
    assert result.json()["retry_count"] == 0


async def test_two_malformed_providers_return_503(api_client, fake_gateway, fake_logger):
    fake_gateway.gemini.generate.side_effect = InvalidProviderResponseError("invalid response")
    fake_gateway.groq.generate.side_effect = InvalidProviderResponseError("invalid response")
    result = await api_client.post(PATH, json=PAYLOAD)
    assert result.status_code == 503
    assert result.json()["detail"]["attempted_providers"] == ["gemini", "groq"]
    assert fake_logger.await_args.kwargs["error_type"] == "AllProvidersFailed"
