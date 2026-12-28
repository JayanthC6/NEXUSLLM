import asyncio

from app.services.cache import cache_service
from app.schemas.chat import GatewayRequest, ChatResponse
from app.core.redis_client import redis_client


async def main():

    request = GatewayRequest(
        prompt="Explain Python",
        provider="groq",
        temperature=0.7,
        max_tokens=512,
        use_cache=True
    )

    key = cache_service.generate_key(request)

    try:

        await redis_client.delete(key)

        print("Cache key:", key)

        result = await cache_service.get(key)

        print("Before caching:", result)

        response = ChatResponse(
            provider="groq",
            model="test-model",
            content="Python is a programming language.",
            latency_ms=1500
        )

        await cache_service.set(key, response)

        cached = await cache_service.get(key)

        print("Cached response:", cached)

        assert cached is not None
        assert cached.cache_hit is True
        assert cached.content == response.content

        print("Cache test passed!")

    finally:

        await redis_client.delete(key)
        await redis_client.aclose()


if __name__ == "__main__":
    asyncio.run(main())