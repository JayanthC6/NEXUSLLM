import math

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.gateway_request import GatewayRequestLog

from app.schemas.analytics import (
    OverviewResponse,
    ProviderAnalytics,
    RequestHistoryItem,
    RequestHistoryResponse,
    TimeSeriesPoint,
    CostAnalyticsResponse
)


class AnalyticsService:

    @staticmethod
    def get_start_date(days: int) -> datetime:

        return datetime.now(timezone.utc) - timedelta(days=days)

    @staticmethod
    def percentage(value: int, total: int) -> float:

        if total == 0:
            return 0.0

        return round((value / total) * 100, 2)

    @staticmethod
    def round_latency(value) -> float | None:

        if value is None:
            return None

        return round(float(value), 2)

    # Overall gateway analytics
    async def get_overview(
        self,
        db: AsyncSession,
        days: int
    ) -> OverviewResponse:

        log = GatewayRequestLog

        start_date = self.get_start_date(days)

        query = select(

            func.count(log.id).label("total_requests"),

            func.count(log.id).filter(
                log.success.is_(True)
            ).label("successful_requests"),

            func.count(log.id).filter(
                log.success.is_(False)
            ).label("failed_requests"),

            func.count(log.id).filter(
                log.status_code == 429
            ).label("rate_limited_requests"),

            func.count(log.id).filter(
                log.cache_hit.is_(True)
            ).label("cache_hits"),

            func.count(log.id).filter(
                log.fallback_used.is_(True)
            ).label("fallback_requests"),

            func.coalesce(
                func.sum(log.retry_count), 0
            ).label("total_retries"),

            func.avg(
                log.gateway_latency_ms
            ).label("average_latency_ms"),

            func.percentile_cont(0.95).within_group(
                log.gateway_latency_ms
            ).label("p95_latency_ms"),

            func.coalesce(
                func.sum(log.total_tokens), 0
            ).label("total_tokens"),

            func.sum(
                log.estimated_cost
            ).label("total_estimated_cost"),

            func.count(
                log.estimated_cost
            ).label("cost_recorded_requests")

        ).where(
            log.created_at >= start_date
        )

        result = await db.execute(query)

        row = result.mappings().one()

        total = row["total_requests"]

        return OverviewResponse(

            total_requests=total,

            successful_requests=row["successful_requests"],

            failed_requests=row["failed_requests"],

            rate_limited_requests=row["rate_limited_requests"],

            success_rate=self.percentage(
                row["successful_requests"], total
            ),

            cache_hits=row["cache_hits"],

            cache_hit_percentage=self.percentage(
                row["cache_hits"], total
            ),

            fallback_requests=row["fallback_requests"],

            total_retries=row["total_retries"],

            average_latency_ms=self.round_latency(
                row["average_latency_ms"]
            ),

            p95_latency_ms=self.round_latency(
                row["p95_latency_ms"]
            ),

            total_tokens=row["total_tokens"],

            total_estimated_cost=row["total_estimated_cost"],

            cost_recorded_requests=row["cost_recorded_requests"],

            cost_unknown_requests=(
                total - row["cost_recorded_requests"]
            )
        )

    # Provider-wise request analytics
    async def get_providers(
        self,
        db: AsyncSession,
        days: int
    ) -> list[ProviderAnalytics]:

        log = GatewayRequestLog

        provider_group = func.coalesce(
            log.provider,
            "unattributed"
        )

        query = select(

            provider_group.label("provider"),

            func.count(log.id).label("total_requests"),

            func.count(log.id).filter(
                log.success.is_(True)
            ).label("successful_requests"),

            func.count(log.id).filter(
                log.success.is_(False)
            ).label("failed_requests"),

            func.count(log.id).filter(
                log.cache_hit.is_(True)
            ).label("cache_hits"),

            func.count(log.id).filter(
                log.fallback_used.is_(True)
            ).label("fallback_requests"),

            func.avg(
                log.gateway_latency_ms
            ).label("average_latency_ms"),

            func.coalesce(
                func.sum(log.total_tokens), 0
            ).label("total_tokens"),

            func.sum(
                log.estimated_cost
            ).label("total_estimated_cost"),

            func.count(
                log.estimated_cost
            ).label("cost_recorded_requests")

        ).where(

            log.created_at >= self.get_start_date(days)

        ).group_by(

            provider_group

        ).order_by(

            func.count(log.id).desc()

        )

        result = await db.execute(query)

        providers = []

        for row in result.mappings().all():

            data = dict(row)

            data["success_rate"] = self.percentage(
                row["successful_requests"],
                row["total_requests"]
            )

            data["average_latency_ms"] = self.round_latency(
                row["average_latency_ms"]
            )

            providers.append(
                ProviderAnalytics(**data)
            )

        return providers

    # Paginated request history
    async def get_requests(
        self,
        db: AsyncSession,
        days: int,
        page: int,
        page_size: int,
        provider: str | None = None,
        status_code: int | None = None
    ) -> RequestHistoryResponse:

        log = GatewayRequestLog

        conditions = [
            log.created_at >= self.get_start_date(days)
        ]

        if provider == "unattributed":

            conditions.append(
                log.provider.is_(None)
            )

        elif provider is not None:

            conditions.append(
                log.provider == provider
            )

        if status_code is not None:

            conditions.append(
                log.status_code == status_code
            )

        count_query = select(
            func.count(log.id)
        ).where(*conditions)

        total = (
            await db.execute(count_query)
        ).scalar_one()

        offset = (page - 1) * page_size

        query = select(log).where(

            *conditions

        ).order_by(

            log.created_at.desc(),
            log.id.desc()

        ).offset(

            offset

        ).limit(

            page_size

        )

        result = await db.execute(query)

        records = result.scalars().all()

        requests = []

        for record in records:

            data = {
                field: getattr(record, field)
                for field in RequestHistoryItem.model_fields
            }

            data["id"] = str(record.id)

            requests.append(
                RequestHistoryItem(**data)
            )

        return RequestHistoryResponse(

            total=total,

            page=page,

            page_size=page_size,

            total_pages=math.ceil(total / page_size),

            requests=requests
        )

    # Historical time-series analytics
    async def get_timeseries(
        self,
        db: AsyncSession,
        days: int,
        interval: str
    ) -> list[TimeSeriesPoint]:

        log = GatewayRequestLog

        bucket = func.date_trunc(
            interval,
            log.created_at,
            "UTC"
        )

        query = select(

            bucket.label("timestamp"),

            func.count(log.id).label("total_requests"),

            func.count(log.id).filter(
                log.success.is_(True)
            ).label("successful_requests"),

            func.count(log.id).filter(
                log.success.is_(False)
            ).label("failed_requests"),

            func.count(log.id).filter(
                log.cache_hit.is_(True)
            ).label("cache_hits"),

            func.avg(
                log.gateway_latency_ms
            ).label("average_latency_ms"),

            func.coalesce(
                func.sum(log.total_tokens), 0
            ).label("total_tokens"),

            func.sum(
                log.estimated_cost
            ).label("estimated_cost")

        ).where(

            log.created_at >= self.get_start_date(days)

        ).group_by(

            bucket

        ).order_by(

            bucket.asc()

        )

        result = await db.execute(query)

        points = []

        for row in result.mappings().all():

            data = dict(row)

            data["average_latency_ms"] = self.round_latency(
                row["average_latency_ms"]
            )

            points.append(
                TimeSeriesPoint(**data)
            )

        return points

    # Token and cost analytics
    async def get_costs(
        self,
        db: AsyncSession,
        days: int
    ) -> CostAnalyticsResponse:

        log = GatewayRequestLog

        query = select(

            func.count(log.id).label("total_requests"),

            func.coalesce(
                func.sum(log.input_tokens), 0
            ).label("input_tokens"),

            func.coalesce(
                func.sum(log.output_tokens), 0
            ).label("output_tokens"),

            func.coalesce(
                func.sum(log.total_tokens), 0
            ).label("total_tokens"),

            func.sum(
                log.estimated_cost
            ).label("total_estimated_cost"),

            func.count(
                log.estimated_cost
            ).label("cost_recorded_requests"),

            func.count(log.id).filter(
                log.cache_hit.is_(True)
            ).label("cache_hits")

        ).where(

            log.created_at >= self.get_start_date(days)

        )

        result = await db.execute(query)

        row = result.mappings().one()

        data = dict(row)

        data["cost_unknown_requests"] = (
            row["total_requests"]
            - row["cost_recorded_requests"]
        )

        return CostAnalyticsResponse(

            **data,

            pricing_note=(
                "Estimates use configured model pricing. "
                "Unknown costs are excluded from the sum. "
                "Failed provider attempts and retries may "
                "not be fully accounted for. "
                "Not an actual billing statement."
            )
        )


analytics_service = AnalyticsService()