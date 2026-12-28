import time

from enum import Enum
from dataclasses import dataclass

from app.core.config import settings


class CircuitState(str, Enum):

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreaker:

    state: CircuitState = CircuitState.CLOSED
    consecutive_failures: int = 0
    opened_at: float = 0.0
    probe_in_progress: bool = False
    generation: int = 0

    def recovery_ready(self) -> bool:

        return (
            self.state == CircuitState.OPEN
            and time.monotonic() - self.opened_at
            >= settings.CIRCUIT_RECOVERY_TIMEOUT
        )

    def allow_request(self) -> int | None:

        if self.state == CircuitState.CLOSED:
            return self.generation

        if self.recovery_ready():
            self.state = CircuitState.HALF_OPEN

        if self.state == CircuitState.HALF_OPEN:

            if self.probe_in_progress:
                return None

            self.probe_in_progress = True

            return self.generation

        return None

    def record_success(self, generation: int):

        if generation != self.generation:
            return

        self.state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.probe_in_progress = False

    def record_failure(self, generation: int):

        if generation != self.generation:
            return

        self.consecutive_failures += 1

        if (
            self.state == CircuitState.HALF_OPEN
            or self.consecutive_failures
            >= settings.CIRCUIT_FAILURE_THRESHOLD
        ):
            self.open_circuit()

    def release_probe(self, generation: int):

        if generation == self.generation:
            self.probe_in_progress = False

    def open_circuit(self):

        self.state = CircuitState.OPEN
        self.opened_at = time.monotonic()
        self.probe_in_progress = False
        self.generation += 1


class CircuitBreakerService:

    def __init__(self):

        self.breakers: dict[str, CircuitBreaker] = {}

    def get_breaker(self, provider: str) -> CircuitBreaker:

        if provider not in self.breakers:

            self.breakers[provider] = CircuitBreaker()

        return self.breakers[provider]

    def get_all_states(self) -> dict:

        return {
            name: {
                "state": breaker.state.value,
                "consecutive_failures":
                    breaker.consecutive_failures,
                "recovery_ready":
                    breaker.recovery_ready(),
                "probe_in_progress":
                    breaker.probe_in_progress
            }
            for name, breaker in self.breakers.items()
        }


circuit_breaker_service = CircuitBreakerService()