"""Native streaming orchestration; retries and fallback only before visible text."""
import asyncio
import time
from dataclasses import dataclass, field

import anyio
import httpx

from app.core.config import settings
from app.core.observability import begin_attempt, circuit_skip, finish_attempt
from app.core.exceptions import AllProvidersFailedError, InvalidProviderResponseError, ProviderContentRejectedError
from app.schemas.chat import ChatResponse
from app.services.circuit_breaker import circuit_breaker_service, CircuitState
from app.services.gateway import gateway_service
from app.services.metrics import metrics_service
from app.services.retry import retry_service


@dataclass
class StreamState:
    started: float = field(default_factory=time.perf_counter)
    attempted: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    response: ChatResponse | None = None
    ttft_ms: float | None = None


async def generate_stream(request, state: StreamState):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + settings.STREAM_TIMEOUT
    order = gateway_service.get_provider_order(request.provider)
    for index, name in enumerate(order):
        breaker = circuit_breaker_service.get_breaker(name)
        for attempt in range(settings.MAX_RETRIES + 1):
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TimeoutError("Stream deadline")
            generation = breaker.allow_request()
            if generation is None:
                state.skipped.append(name)
                circuit_skip(name)
                break
            probe = breaker.state == CircuitState.HALF_OPEN
            state.attempted.append(name)
            started = time.perf_counter()
            first_deadline = loop.time() + min(
                settings.PROVIDER_ATTEMPT_TIMEOUT,
                remaining / 2 if index < len(order) - 1 else remaining,
            )
            source = None
            emitted = False
            final = None
            chunks = []
            observation = begin_attempt(name, "stream", attempt + 1)
            try:
                source = gateway_service.providers[name].stream(request)
                while True:
                    # Timeout scope never spans a yield to the caller.
                    async with asyncio.timeout_at(deadline if emitted else first_deadline):
                        event = await anext(source, None)
                    if event is None:
                        break
                    if event.finish:
                        final = event
                        break
                    if not event.text:
                        continue
                    if not emitted:
                        emitted = True
                        state.ttft_ms = round((time.perf_counter() - state.started) * 1000, 2)
                        state.response = ChatResponse(
                            provider=name, model=event.model, content="", latency_ms=0,
                            fallback_used=name != order[0], attempted_providers=state.attempted.copy(),
                            skipped_providers=state.skipped.copy(),
                            retry_count=len(state.attempted) - len(set(state.attempted)),
                        )
                    chunks.append(event.text)
                    yield event.text
                if not final or not emitted or not "".join(chunks).strip():
                    raise InvalidProviderResponseError("Empty or incomplete stream")
                result = state.response
                result.content = "".join(chunks)
                result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
                result.gateway_latency_ms = round((time.perf_counter() - state.started) * 1000, 2)
                result.finish_reason = final.finish
                result.input_tokens, result.output_tokens, result.total_tokens = final.usage
                finish_attempt(observation, "success")
                breaker.record_success(generation)
                metrics_service.record_success(name, result.latency_ms)
                return
            except (InvalidProviderResponseError, ProviderContentRejectedError, TimeoutError, httpx.HTTPError) as exc:
                finish_attempt(observation, "error")
                metrics_service.record_failure(name)
                eligible = retry_service.is_fallback_eligible(exc)
                if eligible:
                    breaker.record_failure(generation)
                if emitted or not eligible:
                    raise
                retry = (attempt < settings.MAX_RETRIES and not probe
                         and breaker.state == CircuitState.CLOSED and retry_service.is_retryable(exc))
                delay = retry_service.calculate_delay(attempt) if retry else 0
                if not retry or loop.time() + delay >= deadline:
                    break
                await asyncio.sleep(delay)
            except (asyncio.CancelledError, GeneratorExit):
                finish_attempt(observation, "cancelled")
                raise
            except Exception:
                finish_attempt(observation, "error")
                raise
            finally:
                breaker.release_probe(generation)
                if source is not None:
                    with anyio.CancelScope(shield=True):
                        await source.aclose()
    if loop.time() >= deadline:
        raise TimeoutError("Stream deadline")
    raise AllProvidersFailedError(state.attempted)
