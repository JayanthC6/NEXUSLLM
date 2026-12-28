import time
import httpx

from app.core.config import settings
from app.providers.base import BaseProvider
from app.schemas.chat import ChatRequest, ChatResponse


class GroqProvider(BaseProvider):

    @property
    def name(self) -> str:
        return "groq"

    async def generate(
        self, request: ChatRequest
    ) -> ChatResponse:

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

        choices = data.get("choices", [])

        if not choices:
            raise ValueError("Groq returned no choices")

        content = choices[0].get("message", {}).get("content")

        if not content:
            raise ValueError("Groq returned an empty response")

        usage = data.get("usage", {})

        return ChatResponse(
            provider=self.name,
            model=model,
            content=content,
            latency_ms=round(latency_ms, 2),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            total_tokens=usage.get("total_tokens")
        )