from datetime import datetime
from uuid import UUID
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from app.schemas.chat import GatewayRequest

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class TenantCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    rpm: int = Field(default=10, ge=1, le=120)


class TenantSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rpm: int = Field(ge=1, le=120)
    active: bool


class TenantView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    rpm: int
    active: bool
    created_at: datetime


class KeyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name


class KeyView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    prefix: str
    created_at: datetime
    revoked_at: datetime | None


class IssuedKey(BaseModel):
    key: KeyView
    token: str


class TenantChatRequest(GatewayRequest):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=1, max_length=20000)


class UsageView(BaseModel):
    tenant_id: UUID
    days: int
    from_utc: datetime
    to_utc: datetime
    requests: int
    successful: int
    rate_limited: int
    failed: int
    cache_hits: int
    fallbacks: int
    reported_tokens: int
    estimated_cost_usd: str
    unknown_cost_successes: int
