from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):

    prompt: str = Field(min_length=1)

    temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=1.0
    )

    max_tokens: int = Field(
        default=512,
        ge=1,
        le=4096
    )


class GatewayRequest(ChatRequest):

    provider: Literal[
        "auto", "gemini", "groq"
    ] = "auto"
    use_cache:bool=False


class ConversationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=20000)


class ConversationRequest(GatewayRequest):
    """Internal request for the compatibility API; never flatten role boundaries."""

    messages: list[ConversationMessage]
    use_cache: Literal[False] = False


class ChatResponse(BaseModel):

    provider: str
    model: str
    content: str
    latency_ms: float

    fallback_used: bool = False
    cache_hit:bool=False

    attempted_providers: list[str] = Field(
        default_factory=list
    )

    skipped_providers: list[str] = Field(
        default_factory=list
    )

    retry_count: int = 0

    gateway_latency_ms: float | None = None

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    finish_reason: Literal["stop", "length"] | None = None
