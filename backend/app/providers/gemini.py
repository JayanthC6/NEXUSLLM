import time
import httpx

from app.core.config import settings
from app.providers.base import BaseProvider
from app.schemas.chat import ChatRequest, ChatResponse


class GeminiProvider(BaseProvider):

    @property
    def name(self) -> str:
        return "gemini"

    async def generate(   
        self, request: ChatRequest
    ) -> ChatResponse:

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

        start_time = time.perf_counter()

        async with httpx.AsyncClient(
            timeout=settings.REQUEST_TIMEOUT
        ) as client:

            response = await client.post(
                url,
                headers=headers,
                json=payload
            )

            if response.is_error:
                print("Status Code:", response.status_code)
                print("Provider Error:", response.text)

                response.raise_for_status()

        latency_ms = (
            time.perf_counter() - start_time
        ) * 1000

        data = response.json()

        candidates = data.get("candidates", [])

        if not candidates:
            raise ValueError("Gemini returned no candidates")

        parts = candidates[0].get(
            "content", {}
        ).get("parts", [])

        content = "".join(
            part.get("text", "")
            for part in parts
            if not part.get("thought", False)
        )

        if not content:
            raise ValueError("Gemini returned an empty response")

        usage = data.get("usageMetadata", {})

        return ChatResponse(
            provider=self.name,
            model=model,
            content=content,
            latency_ms=round(latency_ms, 2),
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
            total_tokens=usage.get("totalTokenCount")
        )