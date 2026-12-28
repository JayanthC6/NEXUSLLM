from app.services.metrics import metrics_service


class RoutingService:

    def calculate_score(self, provider: str) -> float:

        metrics = metrics_service.get_metrics(provider)

        latency_score = 1 / (
            1 + metrics.average_latency_ms / 1000
        )

        reliability_score = metrics.success_rate

        score = (
            0.6 * reliability_score +
            0.4 * latency_score
        )

        return score

    def select_provider(
        self,
        providers: list[str]
    ) -> str:

        if not providers:
            raise ValueError("No providers available")

        # Collect initial observations
        for provider in providers:

            metrics = metrics_service.get_metrics(provider)

            if metrics.total_requests == 0:
                return provider

        return max(
            providers,
            key=self.calculate_score
        )


routing_service = RoutingService()