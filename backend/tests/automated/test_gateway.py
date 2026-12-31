import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.core.exceptions import (
    AllProvidersFailedError,
    InvalidProviderResponseError,
    ProviderContentRejectedError,
)
from app.services import gateway as gateway_module
from app.services.circuit_breaker import (
    CircuitState, circuit_breaker_service,
)
from app.services.metrics import metrics_service
from tests.automated.helpers import http_error, response_for


async def test_primary_success_has_complete_metadata(fake_gateway, chat_request):
    result = await fake_gateway.service.generate("gemini", chat_request)
    assert result.provider == "gemini"
    assert result.fallback_used is False
    assert result.attempted_providers == ["gemini"]
    assert result.skipped_providers == []
    assert result.retry_count == 0
    assert result.gateway_latency_ms >= 0
    assert result.total_tokens == 30
    fake_gateway.gemini.generate.assert_awaited_once_with(chat_request)
    fake_gateway.groq.generate.assert_not_awaited()
    metric = metrics_service.get_metrics("gemini")
    assert metric.successful_requests == 1
    assert metric.failed_requests == 0


async def test_transient_error_retries_primary(fake_gateway, chat_request):
    fake_gateway.gemini.generate.side_effect = [
        http_error(503), response_for("gemini")
    ]
    result = await fake_gateway.service.generate("gemini", chat_request)
    assert result.provider == "gemini"
    assert result.attempted_providers == ["gemini", "gemini"]
    assert result.retry_count == 1
    assert result.fallback_used is False
    fake_gateway.groq.generate.assert_not_awaited()
    metric = metrics_service.get_metrics("gemini")
    assert metric.total_requests == 2
    assert metric.failed_requests == 1
    assert metric.successful_requests == 1
    assert metric.success_rate == 0.5
    assert circuit_breaker_service.get_breaker("gemini").consecutive_failures == 0


async def test_exhausted_retries_fall_back_to_groq(fake_gateway, chat_request):
    fake_gateway.gemini.generate.side_effect = httpx.ConnectError("offline")
    result = await fake_gateway.service.generate("gemini", chat_request)
    assert result.provider == "groq"
    assert result.fallback_used is True
    assert result.attempted_providers == ["gemini", "gemini", "groq"]
    assert result.retry_count == 1
    assert fake_gateway.gemini.generate.await_count == 2
    fake_gateway.groq.generate.assert_awaited_once()


async def test_upstream_rate_limit_falls_back_without_retry(fake_gateway, chat_request):
    fake_gateway.gemini.generate.side_effect = http_error(429)
    result = await fake_gateway.service.generate("gemini", chat_request)
    assert result.provider == "groq"
    assert result.fallback_used is True
    assert result.attempted_providers == ["gemini", "groq"]
    assert result.retry_count == 0
    fake_gateway.gemini.generate.assert_awaited_once()


@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_permanent_http_error_does_not_retry_or_fallback(
    fake_gateway, chat_request, status
):
    fake_gateway.gemini.generate.side_effect = http_error(status)
    with pytest.raises(httpx.HTTPStatusError) as caught:
        await fake_gateway.service.generate("gemini", chat_request)
    assert caught.value.response.status_code == status
    fake_gateway.gemini.generate.assert_awaited_once()
    fake_gateway.groq.generate.assert_not_awaited()


async def test_both_providers_fail(fake_gateway, chat_request):
    fake_gateway.gemini.generate.side_effect = http_error(503)
    fake_gateway.groq.generate.side_effect = http_error(503)
    with pytest.raises(AllProvidersFailedError) as caught:
        await fake_gateway.service.generate("gemini", chat_request)
    assert caught.value.attempted_providers == [
        "gemini", "gemini", "groq", "groq"
    ]


async def test_open_circuit_is_skipped(fake_gateway, chat_request):
    circuit_breaker_service.get_breaker("gemini").open_circuit()
    result = await fake_gateway.service.generate("gemini", chat_request)
    assert result.provider == "groq"
    assert result.attempted_providers == ["groq"]
    assert result.skipped_providers == ["gemini"]
    assert result.fallback_used is True
    fake_gateway.gemini.generate.assert_not_awaited()


async def test_both_circuits_open_avoids_provider_calls(fake_gateway, chat_request):
    for provider in ("gemini", "groq"):
        circuit_breaker_service.get_breaker(provider).open_circuit()
    with pytest.raises(AllProvidersFailedError) as caught:
        await fake_gateway.service.generate("gemini", chat_request)
    assert caught.value.attempted_providers == []
    fake_gateway.gemini.generate.assert_not_awaited()
    fake_gateway.groq.generate.assert_not_awaited()


async def test_attempt_timeout_cancels_slow_provider_and_falls_back(
    fake_gateway, chat_request, monkeypatch
):
    monkeypatch.setattr(settings, "PROVIDER_ATTEMPT_TIMEOUT", 0.03)
    cancelled = asyncio.Event()

    async def slow(_):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    fake_gateway.gemini.generate.side_effect = slow
    result = await fake_gateway.service.generate("gemini", chat_request)
    assert cancelled.is_set()
    assert result.provider == "groq"
    assert result.retry_count == 0
    assert result.attempted_providers == ["gemini", "groq"]


async def test_gateway_deadline_prevents_attempt(fake_gateway, chat_request, monkeypatch):
    # Replace only the gateway module's clock, never asyncio's global clock.
    clock = iter([0.0, settings.GATEWAY_TIMEOUT + 1])
    monkeypatch.setattr(
        gateway_module, "time",
        SimpleNamespace(
            monotonic=lambda: next(clock), perf_counter=lambda: 0.0
        ),
    )
    with pytest.raises(TimeoutError, match="Gateway deadline exceeded"):
        await fake_gateway.service.generate("gemini", chat_request)
    fake_gateway.gemini.generate.assert_not_awaited()
    fake_gateway.groq.generate.assert_not_awaited()


async def test_recovery_probe_prioritized_and_closes_circuit(fake_gateway, chat_request):
    breaker = circuit_breaker_service.get_breaker("gemini")
    breaker.open_circuit()
    breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1
    result = await fake_gateway.service.generate("auto", chat_request)
    assert result.provider == "gemini"
    assert breaker.state == CircuitState.CLOSED


async def test_failed_half_open_probe_is_not_retried(fake_gateway, chat_request):
    breaker = circuit_breaker_service.get_breaker("gemini")
    breaker.open_circuit()
    breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1
    fake_gateway.gemini.generate.side_effect = http_error(503)
    result = await fake_gateway.service.generate("auto", chat_request)
    assert result.provider == "groq"
    assert result.retry_count == 0
    assert breaker.state == CircuitState.OPEN
    fake_gateway.gemini.generate.assert_awaited_once()


async def test_cancelled_half_open_probe_releases_slot(fake_gateway, chat_request):
    breaker = circuit_breaker_service.get_breaker("gemini")
    breaker.open_circuit()
    breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1
    entered = asyncio.Event()

    async def waiting(_):
        entered.set()
        await asyncio.Event().wait()

    fake_gateway.gemini.generate.side_effect = waiting
    task = asyncio.create_task(fake_gateway.service.generate("auto", chat_request))
    try:
        await asyncio.wait_for(entered.wait(), timeout=1)
        assert breaker.probe_in_progress is True
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert breaker.probe_in_progress is False
    assert breaker.allow_request() is not None


def test_invalid_provider_is_rejected(fake_gateway):
    with pytest.raises(ValueError, match="Unsupported provider"):
        fake_gateway.service.get_provider_order("unknown")


@pytest.mark.parametrize("primary,secondary", [("gemini", "groq"), ("groq", "gemini")])
async def test_malformed_provider_response_should_fall_back(
    fake_gateway, chat_request, primary, secondary
):
    provider = getattr(fake_gateway, primary)
    provider.generate.side_effect = InvalidProviderResponseError("empty upstream response")
    result = await fake_gateway.service.generate(primary, chat_request)
    assert result.provider == secondary
    assert result.fallback_used is True
    assert result.retry_count == 0
    assert result.attempted_providers == [primary, secondary]
    assert metrics_service.get_metrics(primary).failed_requests == 1
    assert circuit_breaker_service.get_breaker(primary).consecutive_failures == 1
    provider.generate.assert_awaited_once()


async def test_both_providers_malformed_return_all_providers_failed(fake_gateway, chat_request):
    for provider in (fake_gateway.gemini, fake_gateway.groq):
        provider.generate.side_effect = InvalidProviderResponseError("invalid response")
    with pytest.raises(AllProvidersFailedError) as caught:
        await fake_gateway.service.generate("gemini", chat_request)
    assert caught.value.attempted_providers == ["gemini", "groq"]


@pytest.mark.parametrize("error", [ValueError("programming error"), ProviderContentRejectedError("filtered")])
async def test_generic_or_policy_errors_do_not_fall_back(fake_gateway, chat_request, error):
    fake_gateway.gemini.generate.side_effect = error
    with pytest.raises(type(error)):
        await fake_gateway.service.generate("gemini", chat_request)
    fake_gateway.groq.generate.assert_not_awaited()


async def test_invalid_response_during_half_open_probe_reopens_circuit(fake_gateway, chat_request):
    breaker = circuit_breaker_service.get_breaker("gemini")
    breaker.open_circuit()
    breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1
    fake_gateway.gemini.generate.side_effect = InvalidProviderResponseError("invalid response")
    result = await fake_gateway.service.generate("auto", chat_request)
    assert result.provider == "groq"
    assert result.retry_count == 0
    assert breaker.state == CircuitState.OPEN
    fake_gateway.gemini.generate.assert_awaited_once()


async def test_concurrent_request_cannot_take_second_recovery_probe(
    fake_gateway, chat_request, monkeypatch
):
    monkeypatch.setattr(settings, "PROVIDER_ATTEMPT_TIMEOUT", 2.0)
    breaker = circuit_breaker_service.get_breaker("gemini")
    breaker.open_circuit()
    breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1
    entered = asyncio.Event()
    release = asyncio.Event()

    async def probe(_):
        entered.set()
        await release.wait()
        return response_for("gemini")

    fake_gateway.gemini.generate.side_effect = probe
    first = asyncio.create_task(fake_gateway.service.generate("gemini", chat_request))
    try:
        await asyncio.wait_for(entered.wait(), timeout=1)
        second = await fake_gateway.service.generate("gemini", chat_request)
        assert second.provider == "groq"
        assert second.skipped_providers == ["gemini"]
        assert second.fallback_used is True
        fake_gateway.gemini.generate.assert_awaited_once()
    finally:
        release.set()
        first_result = await first
    assert first_result.provider == "gemini"
    assert breaker.state == CircuitState.CLOSED
