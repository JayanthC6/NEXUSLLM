"""Fail-closed tenant authentication and atomic shared per-tenant quotas."""
import asyncio
import hashlib
import re
import secrets
from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.redis_client import redis_client
from app.models.tenant import Tenant, TenantApiKey
from app.services.rate_limiter import RateLimiter


@dataclass(frozen=True, slots=True)
class TenantContext:
    tenant_id: UUID
    key_id: UUID
    rpm: int


admin_header = APIKeyHeader(name="X-Nexus-Admin-Key", auto_error=False)
bearer = HTTPBearer(auto_error=False)
TOKEN_PATTERN = re.compile(r"nxl_[A-Za-z0-9_-]{43}")


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return "nxl_" + secrets.token_urlsafe(32)


def configured_admin_key() -> str:
    key = settings.NEXUS_ADMIN_KEY
    value = key.get_secret_value() if key else ""
    if len(value) < 32:
        raise HTTPException(503, "Tenant API is not configured")
    return value


async def require_admin(key: str | None = Depends(admin_header)) -> None:
    expected = configured_admin_key()
    if not key or not secrets.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(401, "Invalid administrator credentials")


def invalid_key() -> HTTPException:
    return HTTPException(401, "Invalid or inactive API key", headers={"WWW-Authenticate": "Bearer"})


async def require_tenant(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> TenantContext:
    configured_admin_key()
    if credentials is None or not TOKEN_PATTERN.fullmatch(credentials.credentials):
        raise invalid_key()
    try:
        async with asyncio.timeout(3):
            async with AsyncSessionLocal() as session:
                row = (await session.execute(
                    select(TenantApiKey.id, Tenant.id, Tenant.rpm)
                    .join(Tenant, Tenant.id == TenantApiKey.tenant_id)
                    .where(TenantApiKey.key_digest == digest_token(credentials.credentials),
                           TenantApiKey.revoked_at.is_(None), Tenant.active.is_(True))
                )).one_or_none()
    except (SQLAlchemyError, TimeoutError, OSError):
        raise HTTPException(503, "Tenant authentication unavailable") from None
    if row is None:
        raise invalid_key()
    return TenantContext(tenant_id=row[1], key_id=row[0], rpm=row[2])


async def check_tenant_limit(tenant: TenantContext) -> None:
    # Independent namespace; all keys belonging to this tenant share the same quota.
    key = f"nexusllm:tenant-rpm:v1:{tenant.tenant_id}"
    try:
        async with asyncio.timeout(3):
            count, ttl = await redis_client.eval(RateLimiter.LUA_SCRIPT, 1, key, 60)
            count, ttl = int(count), max(1, int(ttl))
    except (RedisError, TimeoutError, ValueError, TypeError):
        raise HTTPException(503, "Tenant rate limiting unavailable") from None
    if count > tenant.rpm:
        raise HTTPException(429, {"message": "Tenant rate limit exceeded", "limit": tenant.rpm,
                                  "window_seconds": 60, "retry_after": ttl},
                            headers={"Retry-After": str(ttl)})
