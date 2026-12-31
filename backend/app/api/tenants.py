"""Admin control plane and tenant-facing API. The demo API is unchanged."""
import asyncio
from collections.abc import AsyncIterator
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.chat import execute_chat
from app.core.database import AsyncSessionLocal
from app.models.tenant import Tenant, TenantApiKey, now
from app.schemas.chat import ChatResponse
from app.schemas.tenant import TenantCreate, TenantSettings, TenantView, KeyCreate, KeyView, IssuedKey, TenantChatRequest, UsageView
from app.services.tenant_access import require_admin, require_tenant, TenantContext, digest_token, new_token
from app.services.tenant_usage import summarize_usage


async def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


async def db_session() -> AsyncIterator[AsyncSession]:
    try:
        async with asyncio.timeout(5):
            async with AsyncSessionLocal() as session:
                yield session
    except IntegrityError:
        raise HTTPException(409, "Conflicting tenant or key record") from None
    except (SQLAlchemyError, TimeoutError, OSError):
        raise HTTPException(503, "Tenant database unavailable") from None


admin_router = APIRouter(prefix="/api/v1/admin", tags=["Tenant administration"],
                         dependencies=[Depends(require_admin), Depends(no_store)])
tenant_router = APIRouter(prefix="/api/v1/tenant", tags=["Tenant API"],
                          dependencies=[Depends(no_store)])


async def get_tenant(tenant_id: UUID, db: AsyncSession) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(404, "Tenant not found")
    return tenant


@admin_router.get("/tenants", response_model=list[TenantView])
async def list_tenants(db: AsyncSession = Depends(db_session), offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    return (await db.scalars(select(Tenant).order_by(Tenant.created_at.desc(), Tenant.id).offset(offset).limit(limit))).all()


@admin_router.post("/tenants", response_model=TenantView, status_code=201)
async def create_tenant(body: TenantCreate, db: AsyncSession = Depends(db_session)):
    tenant = Tenant(name=body.name, rpm=body.rpm)
    db.add(tenant)
    await db.commit()
    return tenant


@admin_router.post("/tenants/{tenant_id}/settings", response_model=TenantView)
async def update_tenant(tenant_id: UUID, body: TenantSettings, db: AsyncSession = Depends(db_session)):
    tenant = await get_tenant(tenant_id, db)
    tenant.rpm, tenant.active = body.rpm, body.active
    await db.commit()
    return tenant


@admin_router.get("/tenants/{tenant_id}/keys", response_model=list[KeyView])
async def list_keys(tenant_id: UUID, db: AsyncSession = Depends(db_session), offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    await get_tenant(tenant_id, db)
    return (await db.scalars(select(TenantApiKey).where(TenantApiKey.tenant_id == tenant_id)
                            .order_by(TenantApiKey.created_at.desc(), TenantApiKey.id).offset(offset).limit(limit))).all()


@admin_router.post("/tenants/{tenant_id}/keys", response_model=IssuedKey, status_code=201)
async def issue_key(tenant_id: UUID, body: KeyCreate, db: AsyncSession = Depends(db_session)):
    tenant = await get_tenant(tenant_id, db)
    if not tenant.active:
        raise HTTPException(409, "Tenant is disabled")
    token = new_token()
    key = TenantApiKey(tenant_id=tenant.id, name=body.name, prefix=token[:16], key_digest=digest_token(token))
    db.add(key)
    await db.commit()
    return IssuedKey(key=KeyView.model_validate(key), token=token)


@admin_router.post("/tenants/{tenant_id}/keys/{key_id}/revoke", response_model=KeyView)
async def revoke_key(tenant_id: UUID, key_id: UUID, db: AsyncSession = Depends(db_session)):
    key = (await db.scalars(select(TenantApiKey).where(TenantApiKey.id == key_id, TenantApiKey.tenant_id == tenant_id).with_for_update())).one_or_none()
    if key is None:
        raise HTTPException(404, "Key not found")
    if key.revoked_at is None:
        key.revoked_at = now()
    await db.commit()
    return key


@admin_router.get("/tenants/{tenant_id}/usage", response_model=UsageView)
async def admin_usage(tenant_id: UUID, days: int = Query(7, ge=1, le=30), db: AsyncSession = Depends(db_session)):
    await get_tenant(tenant_id, db)
    return await summarize_usage(db, tenant_id, days)


@tenant_router.get("/usage", response_model=UsageView)
async def tenant_usage(days: int = Query(7, ge=1, le=30), tenant: TenantContext = Depends(require_tenant), db: AsyncSession = Depends(db_session)):
    return await summarize_usage(db, tenant.tenant_id, days)


@tenant_router.post("/chat", response_model=ChatResponse)
async def tenant_chat(body: TenantChatRequest, request: Request, tenant: TenantContext = Depends(require_tenant)):
    return await execute_chat(body, request, tenant)
