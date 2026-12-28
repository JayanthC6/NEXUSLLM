import asyncio

from app.providers.gemini import GeminiProvider
from app.schemas.chat import ChatRequest


async def main():

    provider = GeminiProvider()

    request = ChatRequest(
        prompt="Explain API Gateway in two sentences.",
        temperature=0.3,
        max_tokens=512
    )

    response = await provider.generate(request)

    print(response.model_dump_json(indent=4))


if __name__ == "__main__":
    asyncio.run(main())