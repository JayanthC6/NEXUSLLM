import asyncio

from app.core.redis_client import (
    redis_client,
    check_redis_connection
)


async def main():

    try:

        connected = await check_redis_connection()

        print("Redis connected:", connected)

        await redis_client.set(
            "nexusllm:test",
            "Redis is working",
            ex=60
        )

        value = await redis_client.get("nexusllm:test")

        print("Stored value:", value)

        ttl = await redis_client.ttl("nexusllm:test")

        print("TTL:", ttl, "seconds")

        await redis_client.delete("nexusllm:test")

    finally:

        await redis_client.aclose()


if __name__ == "__main__":
    asyncio.run(main())