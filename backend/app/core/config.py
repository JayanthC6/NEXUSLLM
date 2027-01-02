from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr, Field
from sqlalchemy.engine import URL


class Settings(BaseSettings):

    APP_NAME: str = "NexusLLM"
    APP_VERSION: str = "1.0.0"

    # Public portfolio demo: disabled unless deliberately enabled.
    NEXUS_PUBLIC_DEMO: bool = False
    DEMO_MAX_PROMPT_CHARS: int = Field(default=2000, ge=1, le=2000)
    DEMO_MAX_TOKENS: int = Field(default=1024, ge=1, le=4096)
    DEMO_DAILY_REQUESTS: int = Field(default=30, ge=1)
    DEMO_MINUTE_REQUESTS: int = Field(default=6, ge=1)
    DEMO_CLIENT_MINUTE_REQUESTS: int = Field(default=3, ge=1)

    NEXUS_ADMIN_KEY: SecretStr | None = None

    GEMINI_API_KEY: SecretStr
    GROQ_API_KEY: SecretStr

    GEMINI_MODEL: str = "gemini-3.1-flash-lite"
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    REQUEST_TIMEOUT: float = 30.0

    # Circuit breaker configuration
    CIRCUIT_FAILURE_THRESHOLD: int = Field(default=3, ge=1)
    CIRCUIT_RECOVERY_TIMEOUT: float = Field(default=30.0, gt=0)

    # Retry configuration
    MAX_RETRIES: int = Field(default=1, ge=0, le=5)
    RETRY_BASE_DELAY: float = Field(default=0.5, ge=0)

    # Request deadlines
    PROVIDER_ATTEMPT_TIMEOUT: float = Field(default=8.0, gt=0)
    GATEWAY_TIMEOUT: float = Field(default=20.0, gt=0)

    # Native stream: total lifetime including routing and first content.
    STREAM_TIMEOUT: float = Field(default=60.0, gt=0)

    # Redis configuration
    REDIS_URL: str = "redis://127.0.0.1:6389/0"
    CACHE_ENABLED: bool = True
    CACHE_TTL: int = Field(default=300, gt=0)

    # Rate limiting configuration
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = Field(default=10, ge=1)
    RATE_LIMIT_WINDOW: int = Field(default=60, ge=1)

    # PostgreSQL configuration
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = Field(default=15433, ge=1, le=65535)
    DB_NAME: str = "nexusllm"
    DB_USER: str = "nexusllm_user"
    DB_PASSWORD: SecretStr

    @property
    def database_url(self) -> URL:

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.DB_USER,
            password=self.DB_PASSWORD.get_secret_value(),
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME
        )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
