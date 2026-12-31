import httpx

from app.schemas.chat import ChatResponse


def response_for(provider: str = "gemini", **overrides) -> ChatResponse:
    """Create a fresh provider response for each test call."""
    values = {
        "provider": provider,
        "model": f"test-{provider}-model",
        "content": "A deterministic test response.",
        "latency_ms": 100.0,
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
    }
    values.update(overrides)
    return ChatResponse(**values)


def http_error(status_code: int) -> httpx.HTTPStatusError:
    """Build an upstream HTTP error without sending a request."""
    request = httpx.Request("POST", "https://provider.invalid/chat")
    response = httpx.Response(status_code, request=request)
    return httpx.HTTPStatusError(
        f"Upstream HTTP {status_code}", request=request, response=response
    )
