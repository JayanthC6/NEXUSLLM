import time
import httpx
from app.providers.streaming import upstream_events, parse_groq

from app.core.config import settings
from app.core.exceptions import (
    InvalidProviderResponseError,
    ProviderContentRejectedError
)
from app.providers.base import BaseProvider
from app.schemas.chat import ChatRequest, ChatResponse, ConversationRequest


class GroqProvider(BaseProvider):

    @property
    def name(self) -> str:
        return "groq"

    def _request(self, request: ChatRequest):

        model = settings.GROQ_MODEL

        url = "https://api.groq.com/openai/v1/chat/completions"

        headers = {
            "Authorization": (
                f"Bearer {settings.GROQ_API_KEY.get_secret_value()}"
            ),
            "Content-Type": "application/json"
        }

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": request.prompt
                }
            ],
            "temperature": request.temperature,
            "max_completion_tokens": request.max_tokens
        }

        if isinstance(request, ConversationRequest):
            payload["messages"] = [m.model_dump() for m in request.messages]

        return model, url, headers, payload

    def stream(self, request: ChatRequest):
        model, url, headers, payload = self._request(request)
        payload["stream"] = True
        payload["stream_options"] = {"include_usage": True}
        params = None
        return parse_groq(upstream_events(url, headers, payload, params), model)

    async def generate(self, request: ChatRequest) -> ChatResponse:
        model, url, headers, payload = self._request(request)

        start_time = time.perf_counter()

        async with httpx.AsyncClient(
            timeout=settings.REQUEST_TIMEOUT
        ) as client:

            response = await client.post(
                url,
                headers=headers,
                json=payload
            )

            response.raise_for_status()

        latency_ms = (
            time.perf_counter() - start_time
        ) * 1000

        try:

            data = response.json()
            if not isinstance(data, dict):
                raise InvalidProviderResponseError("Groq returned invalid JSON shape")

            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise InvalidProviderResponseError("Groq returned no choices")

            choice = choices[0]
            if not isinstance(choice, dict):
                raise InvalidProviderResponseError("Groq returned an invalid choice")

            # Do not bypass an explicit upstream content filter.
            if choice.get("finish_reason") == "content_filter":
                raise ProviderContentRejectedError("Groq filtered the response")

            message = choice.get("message")
            if not isinstance(message, dict):
                raise InvalidProviderResponseError("Groq returned an invalid message")
            if message.get("refusal"):
                raise ProviderContentRejectedError("Groq rejected the request")

            content = message.get("content")
            if not isinstance(content, str) or not content.strip():
                raise InvalidProviderResponseError("Groq returned an empty or invalid response")

            usage = data.get("usage") or {}
            if not isinstance(usage, dict):
                raise InvalidProviderResponseError("Groq returned invalid token usage")

            reason = choice.get("finish_reason")
            finish_reason = reason if reason in ("stop", "length") else None
            if isinstance(request, ConversationRequest) and finish_reason is None:
                raise InvalidProviderResponseError("Unsupported Groq finish reason")

            return ChatResponse(
                provider=self.name,
                model=model,
                content=content,
                latency_ms=round(latency_ms, 2),
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
                finish_reason=finish_reason
            )

        except (InvalidProviderResponseError, ProviderContentRejectedError):
            raise

        except (ValueError, TypeError, UnicodeError):
            raise InvalidProviderResponseError(
                "Groq returned malformed response data"
            ) from None
