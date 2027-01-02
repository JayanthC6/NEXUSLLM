"""Bearer-authenticated Chat Completions subset, sharing the tenant gateway."""
import time
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from app.api.chat import execute_chat
from app.api.streaming import start_stream
from app.schemas.openai_compat import (
    MODEL_ALIASES, AssistantMessage, CompletionChoice, CompletionRequest,
    CompletionResponse, CompletionUsage, ModelEntry, ModelList,
)
from app.services.tenant_access import TenantContext, require_tenant


class CompatibilityRoute(APIRoute):
    """Normalize errors locally without changing existing FastAPI endpoints."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def wrapped(request: Request):
            try:
                response = await handler(request)
            except RequestValidationError:
                # Pydantic errors may contain the submitted prompt. Never echo it.
                response = JSONResponse(
                    status_code=400,
                    content={"error": {"message": "Invalid or unsupported completion request; see API documentation.",
                                       "type": "invalid_request_error", "param": None,
                                       "code": "invalid_request"}},
                )
            except HTTPException as exc:
                kind, code, message = {
                    401: ("authentication_error", "invalid_api_key", "Invalid or inactive NexusLLM API key"),
                    429: ("rate_limit_error", "rate_limit_exceeded", "Tenant rate limit exceeded"),
                    502: ("server_error", "upstream_error", "Provider request failed"),
                    503: ("server_error", "service_unavailable", "Gateway service unavailable"),
                    504: ("server_error", "gateway_timeout", "Gateway request timed out"),
                }.get(exc.status_code, ("server_error", "request_failed", "Gateway request failed"))
                response = JSONResponse(
                    status_code=exc.status_code,
                    headers=exc.headers,
                    content={"error": {"message": message, "type": kind, "param": None, "code": code}},
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        return wrapped


router = APIRouter(prefix="/v1", tags=["OpenAI-compatible API"], route_class=CompatibilityRoute)


@router.get("/models", response_model=ModelList)
async def list_models(_tenant: TenantContext = Depends(require_tenant)):
    return ModelList(data=[ModelEntry(id=alias) for alias in MODEL_ALIASES])


@router.post("/chat/completions", response_model=CompletionResponse,
             responses={200: {"content": {"text/event-stream": {}}}})
async def completion(
    body: CompletionRequest,
    request: Request,
    response: Response,
    tenant: TenantContext = Depends(require_tenant),
):
    if body.stream:
        return await start_stream(body.to_gateway(), request, tenant, compatibility=True,
                                  include_usage=bool(body.stream_options and body.stream_options.include_usage))
    result = await execute_chat(body.to_gateway(), request, tenant)
    response.headers["X-Nexus-Provider"] = result.provider
    response.headers["X-Nexus-Fallback"] = str(result.fallback_used).lower()
    # Provider-reported counts only; never substitute zeros for missing data.
    usage = None
    if all(value is not None and value >= 0 for value in
           (result.input_tokens, result.output_tokens, result.total_tokens)):
        usage = CompletionUsage(
            prompt_tokens=result.input_tokens,
            completion_tokens=result.output_tokens,
            total_tokens=result.total_tokens,
        )
    return CompletionResponse(
        id=f"chatcmpl-{uuid4().hex}",
        created=int(time.time()),
        model=result.model,
        choices=[CompletionChoice(
            message=AssistantMessage(content=result.content),
            finish_reason=result.finish_reason,
        )],
        usage=usage,
    )
