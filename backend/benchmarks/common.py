"""Shared, benchmark-only configuration."""
REDIS_URL = "redis://:nexusllm-benchmark-only@127.0.0.1:16389/0"
SCENARIOS = ("baseline", "uncached", "cache-hit", "failover", "rate-limit")
RATE_LIMIT = 10


def payload(run_id: str, scenario: str) -> dict:
    return {
        "prompt": f"NexusLLM synthetic benchmark {run_id}",
        "provider": "gemini",
        "use_cache": scenario == "cache-hit",
        "temperature": 0.2,
        "max_tokens": 64,
    }
