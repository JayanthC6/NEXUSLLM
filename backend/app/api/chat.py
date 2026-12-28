import httpx

from fastapi import APIRouter, HTTPException

from app.schemas.chat import GatewayRequest, ChatResponse
from app.services.gateway import gateway_service
from app.services.metrics import metrics_service

from app.core.exceptions import AllProvidersFailedError
import logging

logger = logging.getLogger(__name__)
from app.services.circuit_breaker import (
    circuit_breaker_service
)


router = APIRouter(
    prefix="/api/v1",
    tags=["LLM Gateway"]
)


@router.post("/chat", response_model=ChatResponse)
async def chat(request: GatewayRequest):

    try:

        return await gateway_service.generate(
            provider_name=request.provider,
            request=request
        )

    except AllProvidersFailedError as error:

        raise HTTPException(
            status_code=503,
            detail={
                "message": "All available provider attempts failed",
                "attempted_providers":
                    error.attempted_providers
            }
        )

    except (TimeoutError, httpx.TimeoutException):

        raise HTTPException(
            status_code=504,
            detail="LLM gateway request timed out"
        )

    except httpx.HTTPStatusError as error:

        status = error.response.status_code

        raise HTTPException(
            status_code=503 if status == 503 else 502,
            detail=f"LLM provider returned HTTP {status}"
        )

    except httpx.RequestError:

        raise HTTPException(
            status_code=502,
            detail="Unable to communicate with LLM provider"
        )

    except ValueError:
        logger.exception("Gateway response processing failed")

        raise HTTPException(
            status_code=502,
            detail="Invalid provider response"
        )


@router.get("/providers")
async def get_providers():

    return {
        "providers":
            gateway_service.get_available_providers()
    }


@router.get("/metrics")
async def get_metrics():

    return {
        "providers":
            metrics_service.get_all_metrics()
    }


@router.get("/circuits")
async def get_circuits():

    for name in gateway_service.get_available_providers():

        circuit_breaker_service.get_breaker(name)

    return {
        "circuits":
            circuit_breaker_service.get_all_states()
    }