from dataclasses import dataclass


@dataclass
class ProviderMetrics:

    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    total_latency_ms: float = 0.0

    @property
    def average_latency_ms(self) -> float:

        if self.successful_requests == 0:
            return 0.0

        return (
            self.total_latency_ms /
            self.successful_requests
        )

    @property
    def success_rate(self) -> float:

        if self.total_requests == 0:
            return 1.0

        return (
            self.successful_requests /
            self.total_requests
        )


class MetricsService:

    def __init__(self):

        self.metrics: dict[str, ProviderMetrics] = {}

    def get_metrics(self, provider: str) -> ProviderMetrics:

        if provider not in self.metrics:
            self.metrics[provider] = ProviderMetrics()

        return self.metrics[provider]

    def record_success(
        self,
        provider: str,
        latency_ms: float
    ):

        metrics = self.get_metrics(provider)

        metrics.total_requests += 1
        metrics.successful_requests += 1
        metrics.total_latency_ms += latency_ms

    def record_failure(self, provider: str):

        metrics = self.get_metrics(provider)

        metrics.total_requests += 1
        metrics.failed_requests += 1

    def get_all_metrics(self) -> dict:

        return {
            name: {
                "total_requests": metric.total_requests,
                "successful_requests": metric.successful_requests,
                "failed_requests": metric.failed_requests,
                "average_latency_ms": round(
                    metric.average_latency_ms, 2
                ),
                "success_rate": round(
                    metric.success_rate * 100, 2
                )
            }
            for name, metric in self.metrics.items()
        }


metrics_service = MetricsService()