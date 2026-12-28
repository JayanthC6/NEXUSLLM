from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class OverviewResponse(BaseModel):

    total_requests: int
    successful_requests: int
    failed_requests: int
    rate_limited_requests: int

    success_rate: float

    cache_hits: int
    cache_hit_percentage: float

    fallback_requests: int
    total_retries: int

    average_latency_ms: float | None
    p95_latency_ms: float | None

    total_tokens: int
    total_estimated_cost: Decimal | None

    cost_recorded_requests: int
    cost_unknown_requests: int


class ProviderAnalytics(BaseModel):

    provider: str

    total_requests: int
    successful_requests: int
    failed_requests: int

    success_rate: float

    cache_hits: int
    fallback_requests: int

    average_latency_ms: float | None

    total_tokens: int
    total_estimated_cost: Decimal | None

    cost_recorded_requests: int


class RequestHistoryItem(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: str

    requested_provider: str
    provider: str | None
    model: str | None

    status_code: int
    success: bool

    cache_hit: bool
    fallback_used: bool
    retry_count: int

    latency_ms: float | None
    gateway_latency_ms: float | None

    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None

    estimated_cost: Decimal | None

    attempted_providers: list[str]
    skipped_providers: list[str]

    error_type: str | None

    created_at: datetime


class RequestHistoryResponse(BaseModel):

    total: int
    page: int
    page_size: int
    total_pages: int

    requests: list[RequestHistoryItem]


class TimeSeriesPoint(BaseModel):

    timestamp: datetime

    total_requests: int
    successful_requests: int
    failed_requests: int

    cache_hits: int

    average_latency_ms: float | None

    total_tokens: int
    estimated_cost: Decimal | None


class CostAnalyticsResponse(BaseModel):

    currency: str = "USD"

    total_requests: int

    input_tokens: int
    output_tokens: int
    total_tokens: int

    total_estimated_cost: Decimal | None

    cost_recorded_requests: int
    cost_unknown_requests: int

    cache_hits: int

    pricing_note: str