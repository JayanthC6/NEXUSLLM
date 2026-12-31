import random
import httpx

from app.core.config import settings
from app.core.exceptions import InvalidProviderResponseError


class RetryService:

    FALLBACK_STATUS_CODES = {
        429, 500, 502, 503, 504
    }

    RETRY_STATUS_CODES = {
        500, 502, 503, 504
    }

    def is_fallback_eligible(self, error: Exception) -> bool:

        if isinstance(error, httpx.HTTPStatusError):

            return (
                error.response.status_code
                in self.FALLBACK_STATUS_CODES
            )

        return isinstance(
            error,
            (
                InvalidProviderResponseError,
                TimeoutError,
                httpx.TimeoutException,
                httpx.NetworkError
            )
        )

    def is_retryable(self, error: Exception) -> bool:

        if isinstance(error, httpx.HTTPStatusError):

            return (
                error.response.status_code
                in self.RETRY_STATUS_CODES
            )

        return isinstance(
            error,
            (
                httpx.ConnectError,
                httpx.ConnectTimeout
            )
        )

    def calculate_delay(self, retry_number: int) -> float:

        delay = (
            settings.RETRY_BASE_DELAY
            * (2 ** retry_number)
        )

        jitter = random.uniform(0, delay * 0.25)

        return delay + jitter


retry_service = RetryService()