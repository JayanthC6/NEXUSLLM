import asyncio
import logging

from decimal import Decimal

from app.core.database import AsyncSessionLocal
from app.models.gateway_request import GatewayRequestLog
from app.schemas.chat import ChatResponse
from app.services.cost_calculator import cost_calculator


logger = logging.getLogger(__name__)


class RequestLogger:

    async def log_request(
        self,
        requested_provider: str,
        status_code: int,
        gateway_latency_ms: float,
        response: ChatResponse | None = None,
        error_type: str | None = None,
        attempted_providers: list[str] | None = None,
        estimated_cost: Decimal | None = None
    ) -> bool:

        try:

            # Calculate estimated LLM cost
            if response is not None and estimated_cost is None:

                estimated_cost = cost_calculator.calculate(
                    response
                )

            async with asyncio.timeout(3):

                async with AsyncSessionLocal() as session:

                    record = GatewayRequestLog(

                        requested_provider=requested_provider,

                        provider=(
                            response.provider
                            if response else None
                        ),

                        model=(
                            response.model
                            if response else None
                        ),

                        status_code=status_code,

                        success=200 <= status_code < 300,

                        cache_hit=(
                            response.cache_hit
                            if response else False
                        ),

                        fallback_used=(
                            response.fallback_used
                            if response else False
                        ),

                        retry_count=(
                            response.retry_count
                            if response
                            else len(attempted_providers or [])
                            - len(set(attempted_providers or []))
                        ),

                        latency_ms=(
                            response.latency_ms
                            if response else None
                        ),

                        gateway_latency_ms=gateway_latency_ms,

                        input_tokens=(
                            response.input_tokens
                            if response else None
                        ),

                        output_tokens=(
                            response.output_tokens
                            if response else None
                        ),

                        total_tokens=(
                            response.total_tokens
                            if response else None
                        ),

                        estimated_cost=estimated_cost,

                        attempted_providers=(
                            response.attempted_providers
                            if response
                            else attempted_providers or []
                        ),

                        skipped_providers=(
                            response.skipped_providers
                            if response else []
                        ),

                        error_type=error_type

                    )

                    session.add(record)

                    await session.commit()

                    logger.info(
                        "Request log saved | Status: %s | Cost: %s",
                        status_code,
                        estimated_cost
                    )

                    return True

        except Exception:

            logger.exception(
                "Failed to persist gateway request"
            )

            return False


request_logger = RequestLogger()