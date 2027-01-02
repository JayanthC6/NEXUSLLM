"""Compatibility contract tests with real tenant rows and simulated upstream I/O."""
import json

import httpx
import pytest
from redis.exceptions import RedisError

from app.core.config import settings
from app.providers import gemini as gemini_module, groq as groq_module
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.schemas.openai_compat import CompletionRequest
from app.services import tenant_access
from tests.automated.helpers import response_for, http_error
from tests.automated.test_providers import install_mock_transport
from tests.automated.test_tenant_access import (
    ADMIN, ROOT, CHAT, USAGE, bearer, create, issue, system,
)

COMPLETIONS = "/v1/chat/completions"
MODELS = "/v1/models"
MESSAGES = [
    {"role": "system", "content": "Answer briefly."},
    {"role": "user", "content": "My favorite color is blue."},
    {"role": "assistant", "content": "Understood."},
    {"role": "user", "content": "Which color?"},
]
BODY = {"model": "nexus-gemini", "messages": MESSAGES, "max_completion_tokens": 128}


async def test_model_list_and_authentication(system):
    client, *_ = system
    token = bearer((await issue(client, await create(client)))["token"])
    for endpoint, method, options in [(MODELS, "GET", {}), (COMPLETIONS, "POST", {"json": BODY})]:
        for headers in ({}, bearer("invalid"), bearer(tenant_access.new_token()), ADMIN):
            result = await client.request(method, endpoint, headers=headers, **options)
            assert result.status_code == 401
            assert result.headers["www-authenticate"] == "Bearer"
            assert result.headers["cache-control"] == "no-store"
            assert result.json()["error"]["code"] == "invalid_api_key"
    models = await client.get(MODELS, headers=token)
    assert models.status_code == 200
    assert models.headers["cache-control"] == "no-store"
    assert models.json()["object"] == "list"
    assert {m["id"] for m in models.json()["data"]} == {"nexus-auto", "nexus-gemini", "nexus-groq"}
    assert (await client.get(USAGE, headers=token)).json()["requests"] == 0


async def test_completion_response_and_tenant_accounting(system):
    client, _, gateway, redis, demo_log, cache = system
    token = bearer((await issue(client, await create(client)))["token"])
    gateway.gemini.generate.side_effect = lambda _: response_for("gemini", finish_reason="stop")
    result = await client.post(COMPLETIONS, headers=token, json=BODY)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert result.headers["x-nexus-provider"] == "gemini"
    assert result.headers["x-nexus-fallback"] == "false"
    data = result.json()
    assert data["id"].startswith("chatcmpl-") and data["created"] > 0
    assert data["object"] == "chat.completion" and data["model"] == "test-gemini-model"
    assert data["choices"] == [{"index": 0, "message": {"role": "assistant", "content": "A deterministic test response."},
                                "finish_reason": "stop", "logprobs": None}]
    assert data["usage"] == {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}
    request = gateway.gemini.generate.await_args.args[0]
    assert [m.model_dump() for m in request.messages] == MESSAGES
    assert request.max_tokens == 128 and request.use_cache is False
    assert not cache and redis.get.await_count == 0
    assert demo_log.await_count == 0
    assert (await client.get(USAGE, headers=token)).json()["requests"] == 1


@pytest.mark.parametrize("overrides", [
    {"stream_options": {"include_usage": True}}, {"model": "gpt-nonexistent"}, {"messages": []},
    {"messages": [{"role": "tool", "content": "unsupported"}]},
    {"messages": [{"role": "user", "content": [{"type": "text", "text": "unsupported"}]}]},
    {"messages": [{"role": "assistant", "content": "bad"}]},
    {"messages": [{"role": "user", "content": "x"}, {"role": "system", "content": "late"}]},
    {"messages": [{"role": "user", "content": "x"}, {"role": "user", "content": "y"}]},
    {"messages": [{"role": "user", "content": "   "}]},
    {"messages": [{"role": "system", "content": "hello"}]},
    {"messages": [{"role": "system", "content": "x"*11000}, {"role": "user", "content": "y"*10000}]},
    {"max_tokens": 32}, {"max_completion_tokens": 0}, {"max_completion_tokens": 4097},
    {"n": 2}, {"temperature": 1.5}, {"tools": []}, {"tenant_id": "private-data-proof"},
])
async def test_reject_unsupported_without_quota_or_echo(system, overrides):
    client, _, gateway, redis, *_ = system
    token = bearer((await issue(client, await create(client)))["token"])
    result = await client.post(COMPLETIONS, headers=token, json={**BODY, **overrides})
    assert result.status_code == 400
    assert result.json()["error"]["type"] == "invalid_request_error"
    assert "private-data-proof" not in result.text and "Answer briefly" not in result.text
    assert gateway.gemini.generate.await_count == 0 and redis.eval.await_count == 0


async def test_shared_quota_revocation_and_independent_tenants(system):
    client, _, gateway, redis, *_ = system
    a, b = await create(client, rpm=2), await create(client, "beta")
    akey = await issue(client, a)
    ka = bearer(akey["token"])
    kb = bearer((await issue(client, b))["token"])
    assert (await client.post(COMPLETIONS, headers=ka, json=BODY)).status_code == 200
    assert (await client.post(CHAT, headers=ka, json={"prompt": "test", "provider": "gemini"})).status_code == 200
    blocked = await client.post(COMPLETIONS, headers=ka, json=BODY)
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "60"
    assert blocked.json()["error"]["code"] == "rate_limit_exceeded"
    assert (await client.post(COMPLETIONS, headers=kb, json=BODY)).status_code == 200
    assert (await client.get(USAGE, headers=ka)).json()["rate_limited"] == 1
    assert (await client.get(USAGE, headers=kb)).json()["requests"] == 1
    await client.post(f"{ROOT}/{a}/keys/{akey['key']['id']}/revoke", headers=ADMIN)
    assert (await client.get(MODELS, headers=ka)).status_code == 401
    assert (await client.post(COMPLETIONS, headers=ka, json=BODY)).status_code == 401
    assert (await client.get(MODELS, headers=kb)).status_code == 200


async def test_fallback_and_missing_usage(system):
    client, _, gateway, *_ = system
    token = bearer((await issue(client, await create(client)))["token"])
    gateway.gemini.generate.side_effect = http_error(503)
    gateway.groq.generate.side_effect = lambda _: response_for(
        "groq", finish_reason="length", total_tokens=None)
    result = await client.post(COMPLETIONS, headers=token, json=BODY)
    assert result.status_code == 200
    assert result.headers["x-nexus-provider"] == "groq"
    assert result.headers["x-nexus-fallback"] == "true"
    assert result.json()["model"] == "test-groq-model"
    assert result.json()["choices"][0]["finish_reason"] == "length"
    assert result.json()["usage"] is None
    assert (await client.get(USAGE, headers=token)).json()["fallbacks"] == 1
    assert gateway.groq.generate.await_args.args[0].messages[-1].content == "Which color?"


async def test_redis_outage_fail_closed(system):
    client, _, gateway, redis, *_ = system
    token = bearer((await issue(client, await create(client)))["token"])
    redis.eval.side_effect = RedisError("simulated")
    result = await client.post(COMPLETIONS, headers=token, json=BODY)
    assert result.status_code == 503 and result.json()["error"]["code"] == "service_unavailable"
    assert gateway.gemini.generate.await_count == 0


@pytest.mark.parametrize("model,expected", [("nexus-auto", "auto"), ("nexus-groq", "groq"), ("nexus-gemini", "gemini")])
def test_alias_and_token_limit_mapping(model, expected):
    request = CompletionRequest(model=model, messages=[{"role": "user", "content": "hello"}], max_tokens=23).to_gateway()
    assert request.provider == expected and request.max_tokens == 23
    assert CompletionRequest(model=model, messages=[{"role": "user", "content": "hello"}]).to_gateway().max_tokens == 512


@pytest.mark.parametrize("reason,expected", [("STOP", "stop"), ("MAX_TOKENS", "length")])
async def test_gemini_preserves_roles(monkeypatch, reason, expected):
    upstream = {"candidates": [{"finishReason": reason, "content": {"parts": [{"text": "Blue."}]}}]}
    requests = install_mock_transport(monkeypatch, gemini_module, upstream)
    result = await GeminiProvider().generate(CompletionRequest(**BODY).to_gateway())
    payload = json.loads(requests[0].content)
    assert payload["systemInstruction"] == {"parts": [{"text": "Answer briefly."}]}
    assert payload["contents"] == [
        {"role": "user", "parts": [{"text": "My favorite color is blue."}]},
        {"role": "model", "parts": [{"text": "Understood."}]},
        {"role": "user", "parts": [{"text": "Which color?"}]},
    ]
    assert result.finish_reason == expected


async def test_groq_preserves_roles(monkeypatch):
    requests = install_mock_transport(monkeypatch, groq_module, {
        "choices": [{"finish_reason": "stop", "message": {"content": "Blue."}}]})
    result = await GroqProvider().generate(CompletionRequest(**BODY).to_gateway())
    assert json.loads(requests[0].content)["messages"] == MESSAGES
    assert result.finish_reason == "stop"


@pytest.mark.parametrize("module,adapter,payload", [
    (gemini_module, GeminiProvider, {"candidates": [{"finishReason": "OTHER", "content": {"parts": [{"text": "partial"}]}}]}),
    (groq_module, GroqProvider, {"choices": [{"finish_reason": "tool_calls", "message": {"content": "partial"}}]}),
])
async def test_unknown_finish_is_not_fabricated(monkeypatch, module, adapter, payload):
    from app.core.exceptions import InvalidProviderResponseError
    install_mock_transport(monkeypatch, module, payload)
    with pytest.raises(InvalidProviderResponseError):
        await adapter().generate(CompletionRequest(**BODY).to_gateway())


async def test_packaged_auth_allowlist(monkeypatch, tmp_path):
    # Use a temporary placeholder frontend only for mount/middleware testing.
    # No real browser or static frontend build is required.
    from pathlib import Path
    import importlib.util

    monkeypatch.setenv("DEMO_PASSWORD", "test-only-password-not-a-secret")
    dist = tmp_path / "web-dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>test only</html>")
    source = Path(__file__).resolve().parents[2] / "app/web.py"
    # Execute the real source from a temporary relative path with test assets.
    p = tmp_path / "app" / "web.py"
    p.parent.mkdir()
    p.write_text(source.read_text())
    spec = importlib.util.spec_from_file_location("compat_web_test", p)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(settings, "NEXUS_ADMIN_KEY", None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=module.app), base_url="http://test") as client:
        for method, path, body in [
            ("GET", "/gateway/v1/models", {}),
            ("POST", "/gateway/v1/chat/completions", BODY),
        ]:
            response = await client.request(method, path, json=body)
            assert response.status_code == 503  # Reached tenant auth (not configured).
            assert response.json()["error"]["code"] == "service_unavailable"
        assert (await client.get("/")).status_code == 401
        assert (await client.get("/gateway/api/v1/admin/tenants")).status_code == 401
        assert (await client.get("/gateway/docs")).status_code == 401
        assert (await client.post("/gateway/api/v1/chat/stream", json={"prompt":"test"})).status_code == 401
        assert (await client.get("/healthz")).status_code == 200


async def test_official_openai_sdk_contract(system):
    """Real SDK serializes requests and parses typed responses via the ASGI app."""
    import httpx2
    from openai import AsyncOpenAI, AuthenticationError, RateLimitError

    client, _, gateway, *_ = system
    tenant = await create(client, rpm=1)
    key = await issue(client, tenant)
    gateway.gemini.generate.side_effect = lambda _: response_for("gemini", finish_reason="stop")

    async def route(request: httpx2.Request) -> httpx2.Response:
        result = await client.request(
            request.method, str(request.url), headers=dict(request.headers),
            content=await request.aread(),
        )
        return httpx2.Response(result.status_code, headers=dict(result.headers), content=result.content)

    async with AsyncOpenAI(
        api_key=key["token"], base_url="http://test/v1", max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(route)),
        _strict_response_validation=True,
    ) as sdk:
        assert "nexus-gemini" in {m.id for m in (await sdk.models.list()).data}
        completion = await sdk.chat.completions.create(
            model="nexus-gemini", messages=MESSAGES, max_completion_tokens=128,
        )
        assert completion.choices[0].message.content == "A deterministic test response."
        assert completion.choices[0].finish_reason == "stop"
        assert completion.usage.total_tokens == 30
        with pytest.raises(RateLimitError):
            await sdk.chat.completions.create(model="nexus-gemini", messages=MESSAGES)
        await client.post(f"{ROOT}/{tenant}/keys/{key['key']['id']}/revoke", headers=ADMIN)
        with pytest.raises(AuthenticationError):
            await sdk.models.list()
