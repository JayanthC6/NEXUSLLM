from app.services.circuit_breaker import CircuitBreaker
from app.core.config import settings


breaker = CircuitBreaker()

print("Initial state:", breaker.state.value)

for i in range(settings.CIRCUIT_FAILURE_THRESHOLD):

    generation = breaker.allow_request()

    if generation is not None:

        breaker.record_failure(generation)

    print(
        f"Failure {i + 1}:",
        breaker.state.value
    )

print(
    "Request allowed:",
    breaker.allow_request() is not None
)

# Simulate cooldown completion without waiting
breaker.opened_at -= settings.CIRCUIT_RECOVERY_TIMEOUT + 1

generation = breaker.allow_request()

print(
    "Recovery request allowed:",
    generation is not None
)

print("Current state:", breaker.state.value)

print(
    "Second probe allowed:",
    breaker.allow_request() is not None
)

if generation is not None:

    breaker.record_success(generation)

print("Final state:", breaker.state.value)

print(
    "Request allowed:",
    breaker.allow_request() is not None
)