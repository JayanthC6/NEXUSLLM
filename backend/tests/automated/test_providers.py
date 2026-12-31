"""Exercise real provider adapters through HTTPX's in-memory transport."""
import json
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.core.exceptions import InvalidProviderResponseError, ProviderContentRejectedError
from app.providers import gemini as gemini_module
from app.providers import groq as groq_module
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider


def install_mock_transport(monkeypatch, module, payload, status=200, *, raw=False):
    requests = []
    real_client = httpx.AsyncClient

    def handler(request):
        requests.append(request)
        return httpx.Response(status, content=payload) if raw else httpx.Response(status, json=payload)

    def client_factory(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    # Replace only this adapter's httpx reference, not the shared library.
    monkeypatch.setattr(module, "httpx", SimpleNamespace(AsyncClient=client_factory))
    return requests


async def test_gemini_http_payload_response_and_token_mapping(monkeypatch, chat_request):
    requests = install_mock_transport(monkeypatch, gemini_module, {
        "candidates": [{
            "content": {"parts": [
                {"text": "Private thought", "thought": True},
                {"text": "Hello "},
                {"text": "world"},
            ]}
        }],
        "usageMetadata": {
            "promptTokenCount": 12, "candidatesTokenCount": 5, "totalTokenCount": 17,
        },
    })
    result = await GeminiProvider().generate(chat_request)
    assert len(requests) == 1
    request = requests[0]
    assert request.url.host == "generativelanguage.googleapis.com"
    assert request.url.path.endswith(f"{settings.GEMINI_MODEL}:generateContent")
    assert request.headers["x-goog-api-key"] == "test-only-gemini-key"
    body = json.loads(request.content)
    assert body["contents"][0]["parts"][0]["text"] == chat_request.prompt
    assert body["generationConfig"]["temperature"] == chat_request.temperature
    assert body["generationConfig"]["maxOutputTokens"] == chat_request.max_tokens
    assert result.provider == "gemini"
    assert result.model == settings.GEMINI_MODEL
    assert result.content == "Hello world"
    assert (result.input_tokens, result.output_tokens, result.total_tokens) == (12, 5, 17)


async def test_groq_http_payload_response_and_token_mapping(monkeypatch, chat_request):
    requests = install_mock_transport(monkeypatch, groq_module, {
        "choices": [{"message": {"content": "Hello world"}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
    })
    result = await GroqProvider().generate(chat_request)
    assert len(requests) == 1
    request = requests[0]
    assert request.url.host == "api.groq.com"
    assert request.url.path == "/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer test-only-groq-key"
    body = json.loads(request.content)
    assert body["model"] == settings.GROQ_MODEL
    assert body["messages"] == [{"role": "user", "content": chat_request.prompt}]
    assert body["temperature"] == chat_request.temperature
    assert body["max_completion_tokens"] == chat_request.max_tokens
    assert result.provider == "groq"
    assert result.model == settings.GROQ_MODEL
    assert result.content == "Hello world"
    assert (result.input_tokens, result.output_tokens, result.total_tokens) == (12, 5, 17)


@pytest.mark.parametrize(
    "module,adapter",
    [(gemini_module, GeminiProvider), (groq_module, GroqProvider)],
)
async def test_provider_http_error_propagates_for_gateway_policy(
    module, adapter, monkeypatch, chat_request
):
    install_mock_transport(
        monkeypatch, module, {"error": "simulated unavailable"}, status=503
    )
    with pytest.raises(httpx.HTTPStatusError) as caught:
        await adapter().generate(chat_request)
    assert caught.value.response.status_code == 503


@pytest.mark.parametrize(
    "module,adapter,payload",
    [
        (gemini_module, GeminiProvider, {"candidates": []}),
        (groq_module, GroqProvider, {"choices": []}),
        (gemini_module, GeminiProvider, {"candidates": [{"content": {"parts": []}}]}),
        (groq_module, GroqProvider, {"choices": [{"message": {"content": ""}}]}),
    ],
)
async def test_provider_rejects_empty_response(module, adapter, payload, monkeypatch, chat_request):
    install_mock_transport(monkeypatch, module, payload)
    with pytest.raises(InvalidProviderResponseError):
        await adapter().generate(chat_request)


@pytest.mark.parametrize("module,adapter", [(gemini_module, GeminiProvider), (groq_module, GroqProvider)])
async def test_provider_invalid_json_is_typed_failure(module, adapter, monkeypatch, chat_request):
    install_mock_transport(monkeypatch, module, "<html>bad upstream response</html>", raw=True)
    with pytest.raises(InvalidProviderResponseError, match="malformed response data"):
        await adapter().generate(chat_request)


@pytest.mark.parametrize(
    "module,adapter,payload",
    [
        (gemini_module, GeminiProvider, ["unexpected array"]),
        (groq_module, GroqProvider, ["unexpected array"]),
        (gemini_module, GeminiProvider, {"candidates": [None]}),
        (groq_module, GroqProvider, {"choices": [None]}),
        (gemini_module, GeminiProvider, {"candidates": [{"content": {"parts": [{"text": 42}]}}]}),
        (groq_module, GroqProvider, {"choices": [{"message": {"content": 42}}]}),
        (gemini_module, GeminiProvider, {"candidates": [{"content": {"parts": [{"text": "  "}]}}]}),
        (groq_module, GroqProvider, {"choices": [{"message": {"content": "  "}}]}),
        (gemini_module, GeminiProvider, {"candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}]}}]}),
        (gemini_module, GeminiProvider, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}], "usageMetadata": {"totalTokenCount": "invalid"}}),
        (groq_module, GroqProvider, {"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": "invalid"}}),
    ],
)
async def test_provider_malformed_shape_or_tokens_are_typed_failures(module, adapter, payload, monkeypatch, chat_request):
    install_mock_transport(monkeypatch, module, payload)
    with pytest.raises(InvalidProviderResponseError):
        await adapter().generate(chat_request)


@pytest.mark.parametrize(
    "module,adapter,payload",
    [
        (gemini_module, GeminiProvider, {"promptFeedback": {"blockReason": "SAFETY"}}),
        (gemini_module, GeminiProvider, {"candidates": [{"finishReason": "SAFETY"}]}),
        (groq_module, GroqProvider, {"choices": [{"finish_reason": "content_filter", "message": {"content": None}}]}),
        (groq_module, GroqProvider, {"choices": [{"message": {"content": None, "refusal": "Request rejected"}}]}),
    ],
)
async def test_explicit_provider_rejection_is_not_malformed(module, adapter, payload, monkeypatch, chat_request):
    install_mock_transport(monkeypatch, module, payload)
    with pytest.raises(ProviderContentRejectedError):
        await adapter().generate(chat_request)


@pytest.mark.parametrize("primary,secondary", [("gemini", "groq"), ("groq", "gemini")])
async def test_real_adapter_failure_recovers_through_gateway(
    primary, secondary, monkeypatch, chat_request
):
    from app.services.gateway import GatewayService

    gemini_payload = (
        {"candidates": []} if primary == "gemini"
        else {"candidates": [{"content": {"parts": [{"text": "fallback answer"}]}}]}
    )
    groq_payload = (
        {"choices": []} if primary == "groq"
        else {"choices": [{"message": {"content": "fallback answer"}}]}
    )
    gemini_requests = install_mock_transport(monkeypatch, gemini_module, gemini_payload)
    groq_requests = install_mock_transport(monkeypatch, groq_module, groq_payload)
    result = await GatewayService().generate(primary, chat_request)
    assert result.provider == secondary
    assert result.content == "fallback answer"
    assert result.fallback_used is True
    assert result.attempted_providers == [primary, secondary]
    assert result.retry_count == 0
    assert len(gemini_requests) == len(groq_requests) == 1


async def test_real_adapter_filtered_response_never_routes_to_alternate(
    monkeypatch, chat_request
):
    from app.services.gateway import GatewayService

    install_mock_transport(
        monkeypatch, gemini_module,
        {"promptFeedback": {"blockReason": "SAFETY"}}
    )
    groq_requests = install_mock_transport(
        monkeypatch, groq_module,
        {"choices": [{"message": {"content": "alternate answer"}}]}
    )
    with pytest.raises(ProviderContentRejectedError):
        await GatewayService().generate("gemini", chat_request)
    assert groq_requests == []


@pytest.mark.parametrize(
    "module,adapter,payload",
    [
        (gemini_module, GeminiProvider, {
            "candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "partial answer"}]}}]
        }),
        (groq_module, GroqProvider, {
            "choices": [{"finish_reason": "length", "message": {"content": "partial answer"}}]
        }),
    ],
)
async def test_valid_token_limited_text_is_not_malformed(module, adapter, payload, monkeypatch, chat_request):
    install_mock_transport(monkeypatch, module, payload)
    result = await adapter().generate(chat_request)
    assert result.content == "partial answer"
