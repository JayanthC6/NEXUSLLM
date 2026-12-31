"""Best-effort, tenant-isolated operational usage accounting (not a billing ledger)."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID
from decimal import Decimal

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import AsyncSessionLocal
from app.models.tenant import TenantRequestLog
from app.schemas.chat import ChatResponse
from app.services.cost_calculator import cost_calculator
from app.services.tenant_access import TenantContext

logger = logging.getLogger(__name__)


async def log_tenant_request(tenant: TenantContext, requested_provider: str, status_code: int,
                             gateway_latency_ms: float, response: ChatResponse | None,
                             error_type: str | None) -> bool:
    try:
        cost = cost_calculator.calculate(response) if response else None
        async with asyncio.timeout(3):
            async with AsyncSessionLocal() as session:
                session.add(TenantRequestLog(
                    tenant_id=tenant.tenant_id, key_id=tenant.key_id,
                    requested_provider=requested_provider, status_code=status_code,
                    gateway_latency_ms=gateway_latency_ms, error_type=error_type,
                    provider=response.provider if response else None,
                    model=response.model if response else None,
                    cache_hit=response.cache_hit if response else False,
                    fallback_used=response.fallback_used if response else False,
                    total_tokens=response.total_tokens if response else None,
                    estimated_cost=cost,
                ))
                await session.commit()
        return True
    except Exception:
        logger.warning("Tenant request metadata could not be persisted")
        return False


async def summarize_usage(session: AsyncSession, tenant_id: UUID, days: int) -> dict:
    log = TenantRequestLog
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    success = log.status_code.between(200, 299)
    result = (await session.execute(
        select(
            func.count().label("requests"),
            func.count().filter(success).label("successful"),
            func.count().filter(log.status_code == 429).label("rate_limited"),
            func.count().filter(~success, log.status_code != 429).label("failed"),
            func.count().filter(log.cache_hit.is_(True)).label("cache_hits"),
            func.count().filter(log.fallback_used.is_(True)).label("fallbacks"),
            func.coalesce(func.sum(log.total_tokens), 0).label("reported_tokens"),
            func.coalesce(func.sum(log.estimated_cost), 0).label("known_cost"),
            func.count().filter(success, log.estimated_cost.is_(None)).label("unknown_cost_successes"),
        ).where(log.tenant_id == tenant_id, log.created_at >= start, log.created_at <= end)
    )).mappings().one()
    data = dict(result)
    data["estimated_cost_usd"] = format(Decimal(data.pop("known_cost")), "f")
    return {"tenant_id": tenant_id, "days": days, "from_utc": start, "to_utc": end, **data}
