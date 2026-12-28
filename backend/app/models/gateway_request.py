import uuid

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    String,
    Integer,
    Boolean,
    Float,
    Numeric,
    DateTime,
    Index,
    func
)

from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class GatewayRequestLog(Base):

    __tablename__ = "gateway_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    requested_provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    provider: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True
    )

    model: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True
    )

    status_code: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    success: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False
    )

    cache_hit: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    fallback_used: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    retry_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    latency_ms: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    gateway_latency_ms: Mapped[float | None] = mapped_column(
        Float,
        nullable=True
    )

    input_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    output_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    total_tokens: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    estimated_cost: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 10),
        nullable=True
    )

    attempted_providers: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False
    )

    skipped_providers: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False
    )

    error_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    __table_args__ = (
        Index(
            "ix_gateway_requests_created_at",
            "created_at"
        ),
        Index(
            "ix_gateway_requests_provider_created_at",
            "provider",
            "created_at"
        ),
        Index(
            "ix_gateway_requests_success_created_at",
            "success",
            "created_at"
        ),
    )