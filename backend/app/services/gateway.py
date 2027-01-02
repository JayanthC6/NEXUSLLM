import asyncio
import time
import logging
import httpx

from app.core.config import settings
from app.core.observability import begin_attempt, circuit_skip, finish_attempt
from app.core.exceptions import (
    AllProvidersFailedError,
    InvalidProviderResponseError
)

from app.providers.base import BaseProvider
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider

from app.schemas.chat import ChatRequest, ChatResponse

from app.services.metrics import metrics_service
from app.services.routing import routing_service
from app.services.retry import retry_service
from app.services.circuit_breaker import (
    circuit_breaker_service,
    CircuitState
)


logger = logging.getLogger(__name__)


class GatewayService:

    def __init__(self):

        self.providers: dict[str, BaseProvider] = {
            "gemini": GeminiProvider(),
            "groq": GroqProvider()
        }

    def get_available_providers(self) -> list[str]:

        return list(self.providers.keys())

    def get_provider_order(
        self,
        provider_name: str
    ) -> list[str]:

        providers = self.get_available_providers()

        if provider_name == "auto":

            # Prioritize providers ready for recovery testing
            recovery_providers = [
                name for name in providers
                if circuit_breaker_service
                .get_breaker(name).recovery_ready()
            ]

            if recovery_providers:
                provider_name = recovery_providers[0]

            else:
                provider_name = routing_service.select_provider(
                    providers
                )

        if provider_name not in self.providers:
            raise ValueError("Unsupported provider")

        return [provider_name] + [
            name for name in providers
            if name != provider_name
        ]

    async def generate(
        self,
        provider_name: str,
        request: ChatRequest
    ) -> ChatResponse:

        start_time = time.perf_counter()

        deadline = (
            time.monotonic() + settings.GATEWAY_TIMEOUT
        )

        provider_order = self.get_provider_order(
            provider_name
        )

        attempted_providers = []
        skipped_providers = []

        for index, name in enumerate(provider_order):

            provider = self.providers[name]

            breaker = circuit_breaker_service.get_breaker(
                name
            )

            for attempt in range(settings.MAX_RETRIES + 1):

                remaining_time = (
                    deadline - time.monotonic()
                )

                if remaining_time <= 0:
                    raise TimeoutError(
                        "Gateway deadline exceeded"
                    )

                generation = breaker.allow_request()

                if generation is None:

                    skipped_providers.append(name)
                    circuit_skip(name)

                    logger.warning(
                        "Skipping %s: circuit unavailable",
                        name
                    )

                    break

                is_recovery_probe = (
                    breaker.state == CircuitState.HALF_OPEN
                )

                attempted_providers.append(name)

                attempt_timeout = min(
                    settings.PROVIDER_ATTEMPT_TIMEOUT,
                    remaining_time
                )

                # Reserve time for another provider
                if index < len(provider_order) - 1:

                    attempt_timeout = min(
                        attempt_timeout,
                        remaining_time / 2
                    )

                observation = begin_attempt(name, "buffered", attempt + 1)
                try:

                    logger.info(
                        "Provider: %s | Attempt: %s",
                        name,
                        attempt + 1
                    )

                    response = await asyncio.wait_for(
                        provider.generate(request),
                        timeout=attempt_timeout
                    )

                    finish_attempt(observation, "success")
                    breaker.record_success(generation)

                    metrics_service.record_success(
                        name,
                        response.latency_ms
                    )

                    response.fallback_used = (
                        name != provider_order[0]
                    )

                    response.attempted_providers = (
                        attempted_providers.copy()
                    )

                    response.skipped_providers = (
                        skipped_providers.copy()
                    )

                    response.retry_count = (
                        len(attempted_providers)
                        - len(set(attempted_providers))
                    )

                    response.gateway_latency_ms = round(
                        (
                            time.perf_counter() - start_time
                        ) * 1000,
                        2
                    )

                    return response

                except (
                    InvalidProviderResponseError,
                    TimeoutError,
                    httpx.HTTPError
                ) as error:

                    finish_attempt(observation, "error")
                    metrics_service.record_failure(name)

                    if not retry_service.is_fallback_eligible(
                        error
                    ):
                        raise

                    breaker.record_failure(generation)

                    logger.warning(
                        "Provider %s failed: %s",
                        name,
                        type(error).__name__
                    )

                    can_retry = (
                        attempt < settings.MAX_RETRIES
                        and retry_service.is_retryable(error)
                        and not is_recovery_probe
                        and breaker.state == CircuitState.CLOSED
                    )

                    if not can_retry:
                        break

                    delay = retry_service.calculate_delay(
                        attempt
                    )

                    remaining_time = (
                        deadline - time.monotonic()
                    )

                    if remaining_time <= delay:
                        break

                    logger.warning(
                        "Retrying %s after %.2f seconds",
                        name,
                        delay
                    )

                    await asyncio.sleep(delay)

                except asyncio.CancelledError:
                    finish_attempt(observation, "cancelled")
                    raise
                except Exception:
                    finish_attempt(observation, "error")
                    raise
                finally:
                    breaker.release_probe(generation)

        if time.monotonic() >= deadline:

            raise TimeoutError(
                "Gateway deadline exceeded"
            )

        raise AllProvidersFailedError(
            attempted_providers
        )


gateway_service = GatewayService()