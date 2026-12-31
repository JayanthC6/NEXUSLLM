from app.core.config import settings
from app.services.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerService,
    CircuitState,
)


def trip(breaker):
    for _ in range(settings.CIRCUIT_FAILURE_THRESHOLD):
        generation = breaker.allow_request()
        assert generation is not None
        breaker.record_failure(generation)


def ready_for_probe(breaker):
    # Move the opening timestamp back; no real cooldown sleep.
    breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1


def test_new_circuit_allows_requests():
    breaker = CircuitBreaker()
    assert breaker.state == CircuitState.CLOSED
    assert breaker.allow_request() == 0


def test_opens_at_failure_threshold():
    breaker = CircuitBreaker()
    for count in (1, 2):
        generation = breaker.allow_request()
        assert generation is not None
        breaker.record_failure(generation)
        assert breaker.consecutive_failures == count
        assert breaker.state == CircuitState.CLOSED
    breaker.record_failure(breaker.allow_request())
    assert breaker.state == CircuitState.OPEN
    assert breaker.allow_request() is None


def test_success_resets_consecutive_failures():
    breaker = CircuitBreaker()
    generation = breaker.allow_request()
    breaker.record_failure(generation)
    breaker.record_success(generation)
    assert breaker.consecutive_failures == 0
    assert breaker.state == CircuitState.CLOSED


def test_open_circuit_blocks_until_cooldown():
    breaker = CircuitBreaker()
    trip(breaker)
    assert breaker.recovery_ready() is False
    assert breaker.allow_request() is None
    ready_for_probe(breaker)
    assert breaker.recovery_ready() is True


def test_only_one_half_open_probe_allowed():
    breaker = CircuitBreaker()
    trip(breaker)
    ready_for_probe(breaker)
    probe = breaker.allow_request()
    assert probe is not None
    assert breaker.state == CircuitState.HALF_OPEN
    assert breaker.probe_in_progress is True
    assert breaker.allow_request() is None


def test_successful_probe_closes_circuit():
    breaker = CircuitBreaker()
    trip(breaker)
    ready_for_probe(breaker)
    probe = breaker.allow_request()
    breaker.record_success(probe)
    assert breaker.state == CircuitState.CLOSED
    assert breaker.consecutive_failures == 0
    assert breaker.probe_in_progress is False
    assert breaker.allow_request() is not None


def test_failed_probe_reopens_circuit():
    breaker = CircuitBreaker()
    trip(breaker)
    ready_for_probe(breaker)
    probe = breaker.allow_request()
    breaker.record_failure(probe)
    assert breaker.state == CircuitState.OPEN
    assert breaker.recovery_ready() is False
    assert breaker.allow_request() is None


def test_stale_success_does_not_close_new_generation():
    breaker = CircuitBreaker()
    stale = breaker.allow_request()
    trip(breaker)
    breaker.record_success(stale)
    assert breaker.state == CircuitState.OPEN
    assert breaker.allow_request() is None


def test_stale_failure_does_not_change_new_generation():
    breaker = CircuitBreaker()
    stale = breaker.allow_request()
    trip(breaker)
    count = breaker.consecutive_failures
    breaker.record_failure(stale)
    assert breaker.consecutive_failures == count


def test_released_probe_allows_replacement_probe():
    breaker = CircuitBreaker()
    trip(breaker)
    ready_for_probe(breaker)
    probe = breaker.allow_request()
    breaker.release_probe(probe)
    assert breaker.state == CircuitState.HALF_OPEN
    assert breaker.allow_request() is not None


def test_provider_breakers_are_independent():
    service = CircuitBreakerService()
    gemini = service.get_breaker("gemini")
    groq = service.get_breaker("groq")
    trip(gemini)
    assert service.get_breaker("gemini") is gemini
    assert groq.state == CircuitState.CLOSED
    assert service.get_all_states()["gemini"]["state"] == "open"
    assert service.get_all_states()["groq"]["state"] == "closed"
