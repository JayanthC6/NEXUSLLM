import time
import httpx
import logging

from fastapi import APIRouter, HTTPException, Request

from app.core.config import settings
from app.core.public_demo import enforce_public_demo
from app.core.observability import cache_decision, complete, set_mode, stage
from app.api.streaming import start_stream
from app.core.exceptions import AllProvidersFailedError

from app.schemas.chat import GatewayRequest, ChatResponse

from app.services.gateway import gateway_service
from app.services.metrics import metrics_service
from app.services.circuit_breaker import circuit_breaker_service
from app.services.cache import cache_service
from app.services.rate_limiter import rate_limiter
from app.services.request_logger import request_logger
from app.services.tenant_access import TenantContext, check_tenant_limit
from app.services.tenant_usage import log_tenant_request


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/v1",
    tags=["LLM Gateway"]
)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: GatewayRequest,
    http_request: Request
):

    """Generate a buffered response. Public demo mode applies shared admission limits."""
    await enforce_public_demo(request, http_request)
    return await execute_chat(request, http_request)


@router.post("/chat/stream", responses={200: {"content": {"text/event-stream": {}}}})
async def chat_stream(request: GatewayRequest, http_request: Request):
    """Native SSE response; public demo limits also apply here. Caching is not supported."""
    if request.use_cache:
        raise HTTPException(status_code=400, detail="Streaming does not support response caching")
    await enforce_public_demo(request, http_request)
    return await start_stream(request, http_request)


async def execute_chat(
    request: GatewayRequest, http_request: Request, tenant: TenantContext | None = None
) -> ChatResponse:
    start_time = time.perf_counter()
    set_mode("buffered")

    response = None
    status_code = 500
    error_type = None
    attempted_providers = []

    try:

        # Step 1: Rate limiting
        with stage("quota.check"):
            if tenant is None:
                await rate_limiter.check_limit(http_request)
            else:
                await check_tenant_limit(tenant)

        cache_key = None

        # Step 2: Cache lookup
        if (
            settings.CACHE_ENABLED
            and request.use_cache
            and request.provider != "auto"
        ):

            cache_key = cache_service.generate_key(request)
            if tenant is not None:
                cache_key = f"nexusllm:tenant-cache:v1:{tenant.tenant_id}:{cache_key.rsplit(':', 1)[-1]}"

            with stage("cache.lookup"):
                cached_response = await cache_service.get(cache_key)

            if cached_response is not None:
                cache_decision("hit")

                if tenant is None:
                    cache_service.record_hit()

                response = cached_response

                response.gateway_latency_ms = round(
                    (time.perf_counter() - start_time) * 1000,
                    2
                )

                status_code = 200

                logger.info("Cache HIT")

                return response

            if tenant is None:
                cache_service.record_miss()

            cache_decision("miss")
            logger.info("Cache MISS")

        else:

            cache_decision("bypass")
            if tenant is None:
                cache_service.record_bypass()

        # Step 3: Execute gateway
        response = await gateway_service.generate(
            provider_name=request.provider,
            request=request
        )

        # Step 4: Store response in cache
        if cache_key is not None:

            with stage("cache.store"):
                await cache_service.set(cache_key, response)

        response.gateway_latency_ms = round(
            (time.perf_counter() - start_time) * 1000,
            2
        )

        status_code = 200

        return response

    except HTTPException as error:

        status_code = error.status_code

        if status_code == 429:
            error_type = "RateLimitExceeded"

        elif status_code == 503:
            error_type = "RateLimiterUnavailable"

        else:
            error_type = "HTTPException"

        raise

    except AllProvidersFailedError as error:

        status_code = 503
        error_type = "AllProvidersFailed"

        attempted_providers = error.attempted_providers

        raise HTTPException(
            status_code=503,
            detail={
                "message": "All available provider attempts failed",
                "attempted_providers": attempted_providers
            }
        )

    except (TimeoutError, httpx.TimeoutException):

        status_code = 504
        error_type = "GatewayTimeout"

        raise HTTPException(
            status_code=504,
            detail="LLM gateway request timed out"
        )

    except httpx.HTTPStatusError as error:

        provider_status = error.response.status_code

        status_code = 503 if provider_status == 503 else 502

        error_type = f"ProviderHTTP{provider_status}"

        raise HTTPException(
            status_code=status_code,
            detail=f"LLM provider returned HTTP {provider_status}"
        )

    except httpx.RequestError:

        status_code = 502
        error_type = "ProviderConnectionError"

        raise HTTPException(
            status_code=502,
            detail="Unable to communicate with LLM provider"
        )

    except ValueError:

        status_code = 502
        error_type = "InvalidProviderResponse"

        logger.exception(
            "Gateway response processing failed"
        )

        raise HTTPException(
            status_code=502,
            detail="Invalid provider response"
        )

    except Exception:

        status_code = 500
        error_type = "InternalServerError"

        logger.exception(
            "Unexpected gateway failure"
        )

        raise HTTPException(
            status_code=500,
            detail="Internal gateway error"
        )

    finally:

        gateway_latency_ms = (
            response.gateway_latency_ms
            if response is not None
            and response.gateway_latency_ms is not None
            else round(
                (time.perf_counter() - start_time) * 1000,
                2
            )
        )

        complete(status_code, response)
        with stage("usage.persist"):
            if tenant is not None:
                await log_tenant_request(
                    tenant, request.provider, status_code, gateway_latency_ms,
                    response, error_type,
                )
            else:
                await request_logger.log_request(
                    requested_provider=request.provider,
                    status_code=status_code,
                    gateway_latency_ms=gateway_latency_ms,
                    response=response,
                    error_type=error_type,
                    attempted_providers=attempted_providers
                )


@router.get("/providers")
async def get_providers():

    return {
        "providers": gateway_service.get_available_providers()
    }


@router.get("/metrics")
async def get_metrics():

    return {
        "providers": metrics_service.get_all_metrics(),
        "cache": cache_service.get_metrics(),
        "rate_limiting": rate_limiter.get_metrics()
    }


@router.get("/circuits")
async def get_circuits():

    for name in gateway_service.get_available_providers():

        circuit_breaker_service.get_breaker(name)

    return {
        "circuits": circuit_breaker_service.get_all_states()
    }
