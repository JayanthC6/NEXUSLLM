from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import SecretStr, Field


class Settings(BaseSettings):

    APP_NAME: str = "NexusLLM"
    APP_VERSION: str = "0.1.0"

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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()