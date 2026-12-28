import hashlib
import json
import logging

from redis.exceptions import RedisError

from app.core.config import settings
from app.core.redis_client import redis_client
from app.schemas.chat import GatewayRequest, ChatResponse


logger = logging.getLogger(__name__)


class CacheService:

    def __init__(self):
        self.hits = 0
        self.misses = 0
        self.bypasses = 0

    # Record cache metrics
    def record_hit(self):
        self.hits += 1

    def record_miss(self):
        self.misses += 1

    def record_bypass(self):
        self.bypasses += 1

    # Return cache analytics
    def get_metrics(self) -> dict:

        total_lookups = self.hits + self.misses

        hit_rate = (
            self.hits / total_lookups * 100
            if total_lookups > 0
            else 0.0
        )

        return {
            "cache_enabled": settings.CACHE_ENABLED,
            "cache_hits": self.hits,
            "cache_misses": self.misses,
            "cache_bypasses": self.bypasses,
            "total_cache_lookups": total_lookups,
            "cache_hit_rate": round(hit_rate, 2),
            "ttl_seconds": settings.CACHE_TTL
        }

    # Generate deterministic SHA-256 cache key
    def generate_key(self, request: GatewayRequest) -> str:

        payload = {
            "version": 1,
            "provider": request.provider,
            "prompt": request.prompt,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
            "gemini_model": settings.GEMINI_MODEL,
            "groq_model": settings.GROQ_MODEL
        }

        serialized = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False
        )

        hashed = hashlib.sha256(
            serialized.encode("utf-8")
        ).hexdigest()

        return f"nexusllm:cache:v1:{hashed}"

    # Retrieve cached response
    async def get(self, key: str) -> ChatResponse | None:

        if not settings.CACHE_ENABLED:
            return None

        try:

            cached = await redis_client.get(key)

            if cached is None:
                return None

            response = ChatResponse.model_validate_json(cached)

            response.cache_hit = True
            response.latency_ms = 0
            response.gateway_latency_ms = None
            response.fallback_used = False
            response.attempted_providers = []
            response.skipped_providers = []
            response.retry_count = 0
            response.input_tokens = None
            response.output_tokens = None
            response.total_tokens = None

            return response

        except (RedisError, ValueError):

            logger.warning("Cache read failed")

            return None

    # Store response with expiration
    async def set(
        self,
        key: str,
        response: ChatResponse
    ) -> None:

        if not settings.CACHE_ENABLED:
            return

        if response.fallback_used:
            return

        try:

            await redis_client.set(
                key,
                response.model_dump_json(),
                ex=settings.CACHE_TTL
            )

        except RedisError:

            logger.warning("Cache write failed")


cache_service = CacheService()