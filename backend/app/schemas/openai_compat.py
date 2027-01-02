"""Supported subset of OpenAI Chat Completions; reject unsupported options."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.chat import ConversationMessage, ConversationRequest

ModelAlias = Literal["nexus-auto", "nexus-gemini", "nexus-groq"]
TokenLimit = Annotated[int, Field(ge=1, le=4096)]
MODEL_ALIASES: dict[str, Literal["auto", "gemini", "groq"]] = {
    "nexus-auto": "auto",
    "nexus-gemini": "gemini",
    "nexus-groq": "groq",
}


class StreamOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    include_usage: bool = False


class CompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: ModelAlias
    messages: list[ConversationMessage] = Field(min_length=1, max_length=64)
    temperature: float = Field(default=0.7, ge=0, le=1)
    max_tokens: TokenLimit | None = None
    max_completion_tokens: TokenLimit | None = None
    stream: bool = False
    stream_options: StreamOptions | None = None
    n: Literal[1] = 1

    @model_validator(mode="after")
    def validate_conversation(self):
        if self.stream_options is not None and not self.stream:
            raise ValueError("stream_options requires stream=true")
        if self.max_tokens is not None and self.max_completion_tokens is not None:
            raise ValueError("Specify only one token limit")
        if sum(len(message.content) for message in self.messages) > 20000:
            raise ValueError("Conversation exceeds 20,000 characters")
        roles = [message.role for message in self.messages]
        first = 0
        while first < len(roles) and roles[first] == "system":
            first += 1
        turns = roles[first:]
        if not turns or turns[-1] != "user" or any(
            role != ("user" if i % 2 == 0 else "assistant")
            for i, role in enumerate(turns)
        ):
            raise ValueError("Use optional system messages followed by alternating user and assistant turns, ending with user")
        if any(not message.content.strip() for message in self.messages):
            raise ValueError("Messages must not be blank")
        return self

    def to_gateway(self) -> ConversationRequest:
        return ConversationRequest(
            prompt=self.messages[-1].content,
            messages=self.messages,
            provider=MODEL_ALIASES[self.model],
            temperature=self.temperature,
            max_tokens=self.max_completion_tokens or self.max_tokens or 512,
            use_cache=False,
        )


class ModelEntry(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int = 0  # Aliases are configuration, not model releases.
    owned_by: str = "nexusllm"


class ModelList(BaseModel):
    object: Literal["list"] = "list"
    data: list[ModelEntry]


class CompletionUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class AssistantMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class CompletionChoice(BaseModel):
    index: int = 0
    message: AssistantMessage
    finish_reason: Literal["stop", "length"] | None
    logprobs: None = None


class CompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[CompletionChoice]
    usage: CompletionUsage | None
