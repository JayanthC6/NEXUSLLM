import time
import httpx
from app.providers.streaming import upstream_events, parse_gemini

from app.core.config import settings
from app.core.exceptions import (
    InvalidProviderResponseError,
    ProviderContentRejectedError
)
from app.providers.base import BaseProvider
from app.schemas.chat import ChatRequest, ChatResponse, ConversationRequest


class GeminiProvider(BaseProvider):

    @property
    def name(self) -> str:
        return "gemini"

    def _request(self, request: ChatRequest):

        model = settings.GEMINI_MODEL

        url = (
            "https://generativelanguage.googleapis.com"
            f"/v1beta/models/{model}:generateContent"
        )

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": (
                settings.GEMINI_API_KEY.get_secret_value()
            )
        }

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": request.prompt}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens
            }
        }

        if isinstance(request, ConversationRequest):
            system_messages = [m.content for m in request.messages if m.role == "system"]
            payload["contents"] = [
                {"role": "model" if m.role == "assistant" else "user",
                 "parts": [{"text": m.content}]}
                for m in request.messages if m.role != "system"
            ]
            if system_messages:
                payload["systemInstruction"] = {"parts": [{"text": text} for text in system_messages]}

        return model, url, headers, payload

    def stream(self, request: ChatRequest):
        model, url, headers, payload = self._request(request)
        url = url.replace(":generateContent", ":streamGenerateContent")
        params = {"alt": "sse"}
        return parse_gemini(upstream_events(url, headers, payload, params), model)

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

        # Limit error translation to upstream decoding/validation, not
        # network requests or unrelated gateway/programming failures.
        try:

            data = response.json()
            if not isinstance(data, dict):
                raise InvalidProviderResponseError("Gemini returned invalid JSON shape")

            feedback = data.get("promptFeedback") or {}
            if not isinstance(feedback, dict):
                raise InvalidProviderResponseError("Gemini returned invalid prompt feedback")
            if feedback.get("blockReason") not in (None, "", "BLOCK_REASON_UNSPECIFIED"):
                raise ProviderContentRejectedError("Gemini blocked the prompt")

            candidates = data.get("candidates")
            if not isinstance(candidates, list) or not candidates:
                raise InvalidProviderResponseError("Gemini returned no candidates")

            candidate = candidates[0]
            if not isinstance(candidate, dict):
                raise InvalidProviderResponseError("Gemini returned an invalid candidate")

            # Never interpret a declared policy/content filter as an outage.
            if candidate.get("finishReason") in (
                "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT",
                "SPII", "IMAGE_SAFETY", "IMAGE_PROHIBITED_CONTENT", "MODEL_ARMOR"
            ):
                raise ProviderContentRejectedError("Gemini filtered the response")

            message = candidate.get("content") or {}
            if not isinstance(message, dict):
                raise InvalidProviderResponseError("Gemini returned invalid content")
            parts = message.get("parts")
            if not isinstance(parts, list):
                raise InvalidProviderResponseError("Gemini returned invalid content parts")

            text_parts = []
            for part in parts:
                if not isinstance(part, dict):
                    raise InvalidProviderResponseError("Gemini returned an invalid part")
                if part.get("thought", False):
                    continue
                # Non-text parts are not supported by this text-only gateway.
                text = part.get("text", "")
                if not isinstance(text, str):
                    raise InvalidProviderResponseError("Gemini returned invalid text")
                text_parts.append(text)
            content = "".join(text_parts)

            if not content.strip():
                raise InvalidProviderResponseError("Gemini returned an empty response")

            usage = data.get("usageMetadata") or {}
            if not isinstance(usage, dict):
                raise InvalidProviderResponseError("Gemini returned invalid token usage")

            reason = candidate.get("finishReason")
            finish_reason = "stop" if reason == "STOP" else "length" if reason == "MAX_TOKENS" else None
            if isinstance(request, ConversationRequest) and finish_reason is None:
                raise InvalidProviderResponseError("Unsupported Gemini finish reason")

            return ChatResponse(
                provider=self.name,
                model=model,
                content=content,
                latency_ms=round(latency_ms, 2),
                input_tokens=usage.get("promptTokenCount"),
                output_tokens=usage.get("candidatesTokenCount"),
                total_tokens=usage.get("totalTokenCount"),
                finish_reason=finish_reason
            )

        except (InvalidProviderResponseError, ProviderContentRejectedError):
            raise

        except (ValueError, TypeError, UnicodeError):
            # Includes JSON decoding and Pydantic validation failures.
            raise InvalidProviderResponseError(
                "Gemini returned malformed response data"
            ) from None
