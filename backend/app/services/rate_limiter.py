import hashlib
import logging

from fastapi import HTTPException, Request
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis_client import redis_client


logger = logging.getLogger(__name__)


class RateLimiter:

    # Atomic Redis operation
    LUA_SCRIPT = """
    local current = redis.call('INCR', KEYS[1])

    if current == 1 then
        redis.call('EXPIRE', KEYS[1], ARGV[1])
    end

    local ttl = redis.call('TTL', KEYS[1])

    if ttl < 0 then
        redis.call('EXPIRE', KEYS[1], ARGV[1])
        ttl = tonumber(ARGV[1])
    end

    return {current, ttl}
    """

    def __init__(self):

        self.allowed_requests = 0
        self.blocked_requests = 0
        self.redis_errors = 0

    def generate_key(self, client_ip: str) -> str:

        hashed_ip = hashlib.sha256(
            client_ip.encode("utf-8")
        ).hexdigest()

        return f"nexusllm:ratelimit:v1:{hashed_ip}"

    async def check_limit(self, request: Request) -> None:

        if not settings.RATE_LIMIT_ENABLED:
            return

        client_ip = (
            request.client.host
            if request.client
            else "unknown"
        )

        key = self.generate_key(client_ip)

        try:

            result = await redis_client.eval(
                self.LUA_SCRIPT,
                1,
                key,
                settings.RATE_LIMIT_WINDOW
            )

            current_count = int(result[0])
            remaining_time = max(1, int(result[1]))

        except RedisError:

            self.redis_errors += 1

            logger.exception("Rate limiter Redis failure")

            raise HTTPException(
                status_code=503,
                detail="Rate limiting service unavailable"
            )

        if current_count > settings.RATE_LIMIT_REQUESTS:

            self.blocked_requests += 1

            logger.warning("Rate limit exceeded")

            raise HTTPException(
                status_code=429,
                detail={
                    "message": "Rate limit exceeded",
                    "limit": settings.RATE_LIMIT_REQUESTS,
                    "window_seconds": settings.RATE_LIMIT_WINDOW,
                    "retry_after": remaining_time
                },
                headers={
                    "Retry-After": str(remaining_time)
                }
            )

        self.allowed_requests += 1

    def get_metrics(self) -> dict:

        return {
            "enabled": settings.RATE_LIMIT_ENABLED,
            "max_requests": settings.RATE_LIMIT_REQUESTS,
            "window_seconds": settings.RATE_LIMIT_WINDOW,
            "allowed_requests": self.allowed_requests,
            "blocked_requests": self.blocked_requests,
            "redis_errors": self.redis_errors
        }


rate_limiter = RateLimiter()