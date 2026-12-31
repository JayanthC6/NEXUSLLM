import pytest

from app.services.metrics import MetricsService, metrics_service
from app.services.routing import RoutingService


def test_empty_metrics_are_neutral():
    metric = MetricsService().get_metrics("gemini")
    assert metric.total_requests == 0
    assert metric.average_latency_ms == 0
    assert metric.success_rate == 1.0


def test_latency_average_uses_successes_only():
    service = MetricsService()
    service.record_success("gemini", 100)
    service.record_success("gemini", 300)
    service.record_failure("gemini")
    result = service.get_all_metrics()["gemini"]
    assert result["total_requests"] == 3
    assert result["successful_requests"] == 2
    assert result["failed_requests"] == 1
    assert result["average_latency_ms"] == 200
    assert result["success_rate"] == 66.67


def test_routing_explores_unobserved_provider():
    route = RoutingService()
    metrics_service.record_success("gemini", 100)
    assert route.select_provider(["gemini", "groq"]) == "groq"


def test_routing_prefers_faster_equally_reliable_provider():
    metrics_service.record_success("gemini", 1000)
    metrics_service.record_success("groq", 100)
    assert RoutingService().select_provider(["gemini", "groq"]) == "groq"


def test_routing_penalizes_unreliable_provider():
    metrics_service.record_success("gemini", 100)
    metrics_service.record_failure("gemini")
    metrics_service.record_success("groq", 300)
    assert RoutingService().select_provider(["gemini", "groq"]) == "groq"


def test_no_providers_is_an_error():
    with pytest.raises(ValueError, match="No providers available"):
        RoutingService().select_provider([])
