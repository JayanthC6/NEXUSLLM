import httpx
import pytest

from app.core.config import settings
from app.core.exceptions import InvalidProviderResponseError, ProviderContentRejectedError
from app.services.retry import RetryService
from tests.automated.helpers import http_error


@pytest.mark.parametrize(
    "status,fallback,retry",
    [
        (400, False, False),
        (401, False, False),
        (403, False, False),
        (404, False, False),
        (429, True, False),
        (500, True, True),
        (502, True, True),
        (503, True, True),
        (504, True, True),
    ],
)
def test_http_error_policy(status, fallback, retry):
    policy = RetryService()
    error = http_error(status)
    assert policy.is_fallback_eligible(error) is fallback
    assert policy.is_retryable(error) is retry


@pytest.mark.parametrize(
    "error,fallback,retry",
    [
        (httpx.ConnectError("offline"), True, True),
        (httpx.ConnectTimeout("connect timeout"), True, True),
        (httpx.ReadTimeout("read timeout"), True, False),
        (httpx.ReadError("connection interrupted"), True, False),
        (TimeoutError("deadline"), True, False),
        (ValueError("bad payload"), False, False),
        (InvalidProviderResponseError("malformed response"), True, False),
        (ProviderContentRejectedError("blocked response"), False, False),
    ],
)
def test_exception_policy(error, fallback, retry):
    policy = RetryService()
    assert policy.is_fallback_eligible(error) is fallback
    assert policy.is_retryable(error) is retry


@pytest.mark.parametrize("attempt", [0, 1, 2, 3])
def test_exponential_backoff_with_bounded_jitter(monkeypatch, attempt):
    monkeypatch.setattr(settings, "RETRY_BASE_DELAY", 0.5)
    base = 0.5 * 2 ** attempt
    delay = RetryService().calculate_delay(attempt)
    assert base <= delay <= base * 1.25
