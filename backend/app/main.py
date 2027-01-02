import logging

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.analytics import router as analytics_router
from app.api.settings import router as settings_router
from app.api.tenants import admin_router, tenant_router
from app.api.openai_compat import router as openai_router

from app.core.database import close_database
from app.core.config import settings
from app.core.public_demo import PublicDemoBodyLimit, demo_limits
from app.core.observability import ObservabilityMiddleware, start_observability, stop_observability
from app.core.redis_client import redis_client


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s"
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("NexusLLM gateway starting")
    start_observability()

    try:
        yield

    finally:

        logger.info("Closing NexusLLM resources")

        try:
            await redis_client.aclose()

        finally:
            try:
                await close_database()
            finally:
                await stop_observability()

        logger.info("NexusLLM shutdown completed")


app = FastAPI(
    title="NexusLLM",
    description="Intelligent LLM Gateway with Smart Fallbacks",
    version=settings.APP_VERSION,
    lifespan=lifespan
)


app.add_middleware(
    CORSMiddleware,

    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174"
    ],

    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "X-Nexus-Admin-Key"],
    expose_headers=["X-Nexus-Trace-Id", "X-Nexus-Request-Id"]
)


app.add_middleware(PublicDemoBodyLimit)
app.add_middleware(ObservabilityMiddleware)


# Register API routers
app.include_router(chat_router)
app.include_router(analytics_router)
app.include_router(settings_router)
app.include_router(admin_router)
app.include_router(tenant_router)
app.include_router(openai_router)


@app.get("/")
async def root():

    return {
        "service": "NexusLLM",
        "version": settings.APP_VERSION,
        "public_demo": settings.NEXUS_PUBLIC_DEMO,
        "demo_limits": demo_limits(),
        "message": "LLM Gateway is running"
    }


@app.get("/health")
async def health_check():

    return {
        "status": "healthy"
    }
