from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    Query,
    HTTPException
)

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import get_db

from app.services.analytics import analytics_service

from app.schemas.analytics import (
    OverviewResponse,
    ProviderAnalytics,
    RequestHistoryResponse,
    TimeSeriesPoint,
    CostAnalyticsResponse
)


router = APIRouter(

    prefix="/api/v1/analytics",

    tags=["Analytics"]
)


@router.get(
    "/overview",
    response_model=OverviewResponse
)
async def get_overview(

    days: int = Query(default=7, ge=1, le=365),

    db: AsyncSession = Depends(get_db)

):

    try:

        return await analytics_service.get_overview(
            db=db,
            days=days
        )

    except SQLAlchemyError:

        raise HTTPException(
            status_code=503,
            detail="Analytics database unavailable"
        )


@router.get(
    "/providers",
    response_model=list[ProviderAnalytics]
)
async def get_providers(

    days: int = Query(default=7, ge=1, le=365),

    db: AsyncSession = Depends(get_db)

):

    try:

        return await analytics_service.get_providers(
            db=db,
            days=days
        )

    except SQLAlchemyError:

        raise HTTPException(
            status_code=503,
            detail="Analytics database unavailable"
        )


@router.get(
    "/requests",
    response_model=RequestHistoryResponse
)
async def get_requests(

    days: int = Query(default=7, ge=1, le=365),

    page: int = Query(default=1, ge=1, le=10000),

    page_size: int = Query(default=20, ge=1, le=100),

    provider: Literal[
        "gemini",
        "groq",
        "unattributed"
    ] | None = None,

    status_code: int | None = Query(
        default=None,
        ge=100,
        le=599
    ),

    db: AsyncSession = Depends(get_db)

):

    try:

        return await analytics_service.get_requests(
            db=db,
            days=days,
            page=page,
            page_size=page_size,
            provider=provider,
            status_code=status_code
        )

    except SQLAlchemyError:

        raise HTTPException(
            status_code=503,
            detail="Analytics database unavailable"
        )


@router.get(
    "/timeseries",
    response_model=list[TimeSeriesPoint]
)
async def get_timeseries(

    days: int = Query(default=7, ge=1, le=365),

    interval: Literal["hour", "day"] = "day",

    db: AsyncSession = Depends(get_db)

):

    if interval == "hour" and days > 30:

        raise HTTPException(
            status_code=400,
            detail="Hourly analytics supports up to 30 days"
        )

    try:

        return await analytics_service.get_timeseries(
            db=db,
            days=days,
            interval=interval
        )

    except SQLAlchemyError:

        raise HTTPException(
            status_code=503,
            detail="Analytics database unavailable"
        )


@router.get(
    "/costs",
    response_model=CostAnalyticsResponse
)
async def get_costs(

    days: int = Query(default=7, ge=1, le=365),

    db: AsyncSession = Depends(get_db)

):

    try:

        return await analytics_service.get_costs(
            db=db,
            days=days
        )

    except SQLAlchemyError:

        raise HTTPException(
            status_code=503,
            detail="Analytics database unavailable"
        )