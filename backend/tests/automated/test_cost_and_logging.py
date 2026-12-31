from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.services import cost_calculator as cost_module
from app.services import request_logger as log_module
from app.services.cost_calculator import CostCalculator
from app.services.request_logger import RequestLogger
from tests.automated.helpers import response_for


def test_cost_calculation_uses_decimal_and_token_units(monkeypatch):
    monkeypatch.setattr(
        cost_module, "MODEL_PRICING",
        {("gemini", "test-gemini-model"): {
            "input": Decimal("0.1"), "output": Decimal("0.4"),
        }},
    )
    response = response_for(input_tokens=1000, output_tokens=2000)
    assert CostCalculator().calculate(response) == Decimal("0.0009000000")


def test_cache_hit_is_zero_provider_cost():
    assert CostCalculator().calculate(
        response_for(cache_hit=True)
    ) == Decimal("0.0000000000")


def test_unknown_model_cost_is_not_fabricated(monkeypatch):
    monkeypatch.setattr(cost_module, "MODEL_PRICING", {})
    assert CostCalculator().calculate(response_for()) is None


@pytest.mark.parametrize("input_tokens", [None, -1])
def test_missing_or_invalid_token_usage_cost_unknown(monkeypatch, input_tokens):
    monkeypatch.setattr(
        cost_module, "MODEL_PRICING",
        {("gemini", "test-gemini-model"): {
            "input": Decimal("0.1"), "output": Decimal("0.4"),
        }},
    )
    assert CostCalculator().calculate(
        response_for(input_tokens=input_tokens)
    ) is None


def mock_session(monkeypatch, commit_error=None):
    session = SimpleNamespace(
        add=Mock(),
        commit=AsyncMock(side_effect=commit_error),
    )
    context = AsyncMock()
    context.__aenter__.return_value = session
    monkeypatch.setattr(log_module, "AsyncSessionLocal", Mock(return_value=context))
    return session


async def test_request_logger_persists_response_metadata(monkeypatch):
    session = mock_session(monkeypatch)
    result = await RequestLogger().log_request(
        requested_provider="gemini",
        status_code=200,
        gateway_latency_ms=115.0,
        response=response_for("groq", fallback_used=True, retry_count=1,
                              attempted_providers=["gemini", "gemini", "groq"]),
        estimated_cost=Decimal("0.000012"),
    )
    assert result is True
    record = session.add.call_args.args[0]
    assert record.requested_provider == "gemini"
    assert record.provider == "groq"
    assert record.success is True
    assert record.fallback_used is True
    assert record.retry_count == 1
    assert record.total_tokens == 30
    assert record.estimated_cost == Decimal("0.000012")
    session.commit.assert_awaited_once()


async def test_request_logger_handles_database_failure(monkeypatch):
    session = mock_session(monkeypatch, commit_error=RuntimeError("database offline"))
    result = await RequestLogger().log_request(
        requested_provider="gemini", status_code=503,
        gateway_latency_ms=120.0, error_type="AllProvidersFailed",
        attempted_providers=["gemini", "gemini", "groq"],
    )
    assert result is False
    record = session.add.call_args.args[0]
    assert record.success is False
    assert record.retry_count == 1
    assert record.error_type == "AllProvidersFailed"
    session.commit.assert_awaited_once()
