"""Parse native provider SSE; never split an already-completed response."""
import json
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Literal

import anyio
import httpx

from app.core.config import settings
from app.core.exceptions import InvalidProviderResponseError, ProviderContentRejectedError


@dataclass(frozen=True)
class Delta:
    model: str
    text: str = ""
    finish: Literal["stop", "length"] | None = None
    usage: tuple[int | None, int | None, int | None] = (None, None, None)


async def upstream_events(url, headers, payload, params=None) -> AsyncIterator[str]:
    # Keep upstream sockets open only while consuming the generator.
    stack = AsyncExitStack()
    try:
        client = await stack.enter_async_context(httpx.AsyncClient(timeout=settings.REQUEST_TIMEOUT))
        response = await stack.enter_async_context(client.stream(
            "POST", url, headers={**headers, "Accept": "text/event-stream"},
            json=payload, params=params,
        ))
        response.raise_for_status()
        if "text/event-stream" not in response.headers.get("content-type", "").lower():
            raise InvalidProviderResponseError("Expected upstream SSE")
        lines = []
        size = 0
        async for line in response.aiter_lines():
            if not line:
                if lines:
                    yield "\n".join(lines)
                    lines.clear()
                    size = 0
            elif line.startswith("data:"):
                value = line[5:].removeprefix(" ")
                size += len(value)
                if size > 1_000_000:
                    raise InvalidProviderResponseError("Oversized upstream event")
                lines.append(value)
        if lines:
            raise InvalidProviderResponseError("Incomplete upstream SSE event")
    finally:
        with anyio.CancelScope(shield=True):
            await stack.aclose()


def obj(value):
    if not isinstance(value, dict):
        raise InvalidProviderResponseError("Invalid upstream object")
    return value


def decode(raw):
    try:
        data = obj(json.loads(raw))
    except (ValueError, TypeError):
        raise InvalidProviderResponseError("Invalid upstream JSON event") from None
    if "error" in data:
        # Embedded upstream errors lack a trustworthy HTTP status. Do not
        # bypass a possible policy rejection by failing over.
        raise ProviderContentRejectedError("Upstream returned an error event")
    return data


def counts(value, keys):
    usage = obj(value)
    return tuple(v if type(v) is int and v >= 0 else None for v in (usage.get(k) for k in keys))


def one(items):
    if not isinstance(items, list) or len(items) > 1:
        raise InvalidProviderResponseError("Expected at most one upstream choice")
    return obj(items[0]) if items else {}


async def parse_gemini(events, model) -> AsyncIterator[Delta]:
    reason = None
    usage = (None, None, None)
    try:
        async for raw in events:
            data = decode(raw)
            feedback = obj(data.get("promptFeedback") or {})
            if feedback.get("blockReason") not in (None, "", "BLOCK_REASON_UNSPECIFIED"):
                raise ProviderContentRejectedError("Gemini blocked the prompt")
            candidate = one(data.get("candidates", []))
            finish = candidate.get("finishReason")
            if finish in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT",
                          "SPII", "IMAGE_SAFETY", "IMAGE_PROHIBITED_CONTENT", "MODEL_ARMOR"):
                raise ProviderContentRejectedError("Gemini filtered the response")
            if finish not in (None, "", "FINISH_REASON_UNSPECIFIED", "STOP", "MAX_TOKENS"):
                raise InvalidProviderResponseError("Unsupported Gemini finish reason")
            parts = obj(candidate.get("content") or {}).get("parts", [])
            if not isinstance(parts, list):
                raise InvalidProviderResponseError("Invalid Gemini parts")
            for part in parts:
                part = obj(part)
                if part.get("thought"):
                    continue
                text = part.get("text", "")
                if not isinstance(text, str):
                    raise InvalidProviderResponseError("Invalid Gemini text")
                if text:
                    if reason:
                        raise InvalidProviderResponseError("Text after finish")
                    yield Delta(model, text)
            if finish in ("STOP", "MAX_TOKENS"):
                reason = "stop" if finish == "STOP" else "length"
            if "usageMetadata" in data:
                usage = counts(data["usageMetadata"], ("promptTokenCount", "candidatesTokenCount", "totalTokenCount"))
        if not reason:
            raise InvalidProviderResponseError("Gemini stream ended without finish reason")
        yield Delta(model, finish=reason, usage=usage)
    finally:
        with anyio.CancelScope(shield=True):
            await events.aclose()


async def parse_groq(events, model) -> AsyncIterator[Delta]:
    reason = None
    usage = (None, None, None)
    done = False
    try:
        async for raw in events:
            if raw == "[DONE]":
                done = True
                break
            data = decode(raw)
            choice = one(data.get("choices", []))
            delta = obj(choice.get("delta") or {})
            finish = choice.get("finish_reason")
            if finish == "content_filter" or delta.get("refusal"):
                raise ProviderContentRejectedError("Groq filtered the response")
            if finish not in (None, "stop", "length"):
                raise InvalidProviderResponseError("Unsupported Groq finish reason")
            text = delta.get("content")
            if text is not None and not isinstance(text, str):
                raise InvalidProviderResponseError("Invalid Groq text")
            if text:
                if reason:
                    raise InvalidProviderResponseError("Text after finish")
                yield Delta(model, text)
            if finish:
                reason = finish
            reported = data.get("usage")
            if reported is None:
                reported = obj(data.get("x_groq") or {}).get("usage")
            if reported is not None:
                usage = counts(reported, ("prompt_tokens", "completion_tokens", "total_tokens"))
        if not done or not reason:
            raise InvalidProviderResponseError("Incomplete Groq stream")
        yield Delta(model, finish=reason, usage=usage)
    finally:
        with anyio.CancelScope(shield=True):
            await events.aclose()
