import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from redis.exceptions import ConnectionError
from starlette.requests import Request

from app.api import chat as chat_module
from app.core import public_demo as demo
from app.core.config import settings
from app.main import app as gateway
from app.schemas.chat import GatewayRequest
from tests.automated.helpers import response_for


@pytest.fixture
def public_mode(monkeypatch):
    monkeypatch.setattr(settings, "NEXUS_PUBLIC_DEMO", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    redis = SimpleNamespace(eval=AsyncMock(return_value=0))
    monkeypatch.setattr(demo, "redis_client", redis)
    return redis


def packaged_app(monkeypatch, tmp_path, password="test-only-password-not-a-secret"):
    monkeypatch.setenv("DEMO_PASSWORD", password)
    dist = tmp_path / "web-dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "main.js").write_text("/* test */")
    (dist / "index.html").write_text("<html>test only</html>")
    original = Path(__file__).resolve().parents[2] / "app/web.py"
    source = tmp_path / "app" / "web.py"
    source.parent.mkdir()
    source.write_text(original.read_text())
    spec = importlib.util.spec_from_file_location("public_web_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


@pytest.mark.parametrize("mode", [False, True])
async def test_metadata_version(monkeypatch, mode):
    monkeypatch.setattr(settings, "NEXUS_PUBLIC_DEMO", mode)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway), base_url="http://test") as client:
        info = (await client.get("/")).json()
        assert info["version"] == (await client.get("/openapi.json")).json()["info"]["version"] == settings.APP_VERSION
        assert info["public_demo"] == mode
        assert (info["demo_limits"] is not None) == mode
        assert "GEMINI_API_KEY" not in str(info)


async def test_public_allowlist_and_admin_boundary(monkeypatch, tmp_path, public_mode):
    monkeypatch.setattr(settings, "NEXUS_ADMIN_KEY", SecretStr("test-only-" + "x"*32))
    app = packaged_app(monkeypatch, tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for path in ("/", "/playground", "/api-keys", "/requests", "/assets/main.js",
                     "/gateway/", "/gateway/docs", "/gateway/openapi.json", "/gateway/health",
                     "/gateway/api/v1/providers", "/gateway/api/v1/settings"):
            assert (await client.get(path)).status_code == 200, path
        root = "/gateway/api/v1/admin/tenants"
        tenant = "41b9ac45-5b1a-4d6d-b11d-174313774b2a"
        for method, path in (
            ("GET", root), ("POST", root),
            ("GET", f"{root}/{tenant}/keys"), ("GET", f"{root}/{tenant}/usage"),
            ("POST", f"{root}/{tenant}/settings"), ("POST", f"{root}/{tenant}/keys"),
            ("POST", f"{root}/{tenant}/keys/{tenant}/revoke"),
        ):
            result = await client.request(method, path, json={})
            assert result.status_code == 401
            assert result.json()["detail"] == "Invalid administrator credentials"
            assert "www-authenticate" not in result.headers
        for method, path in (("GET", "/gateway/api/v1/tenant/usage"), ("GET", "/gateway/v1/models"),
                             ("POST", "/gateway/v1/chat/completions"), ("POST", "/gateway/api/v1/tenant/chat")):
            assert (await client.request(method, path, json={})).status_code == 401
        for method, path in (("GET", "/gateway/private"), ("POST", "/gateway/api/v1/metrics"),
                             ("GET", "/gateway/api/v1/admin/other"), ("GET", "/.env")):
            result = await client.request(method, path)
            assert result.status_code == 401 and "Basic" in result.headers["www-authenticate"]
        assert public_mode.eval.await_count == 0


def test_public_mode_requires_fallback_password(monkeypatch, tmp_path, public_mode):
    monkeypatch.delenv("RENDER", raising=False)
    with pytest.raises(RuntimeError, match="DEMO_PASSWORD"):
        packaged_app(monkeypatch, tmp_path, password="")


@pytest.mark.parametrize("route", ["/api/v1/chat", "/api/v1/chat/stream"])
async def test_admission_validation_and_rejection(monkeypatch, public_mode, route):
    buffered = AsyncMock(return_value=response_for("gemini"))
    streaming = AsyncMock(return_value=response_for("gemini"))
    monkeypatch.setattr(chat_module, "execute_chat", buffered)
    monkeypatch.setattr(chat_module, "start_stream", streaming)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway), base_url="http://test") as client:
        assert (await client.post(route, json={"prompt": "x"*(settings.DEMO_MAX_PROMPT_CHARS+1)})).status_code == 422
        assert (await client.post(route, json={"prompt": "test", "max_tokens": settings.DEMO_MAX_TOKENS+1})).status_code == 422
        assert (await client.post(route, json={"prompt": ""})).status_code == 422
        assert public_mode.eval.await_count == 0
        assert (await client.post(route, json={"prompt": "x"*settings.DEMO_MAX_PROMPT_CHARS})).status_code == 200
        public_mode.eval.return_value = 31
        blocked = await client.post(route, json={"prompt": "test"})
        assert blocked.status_code == 429 and blocked.headers["retry-after"] == "31"
        public_mode.eval.side_effect = ConnectionError("test")
        assert (await client.post(route, json={"prompt": "test"})).status_code == 503
        assert buffered.await_count + streaming.await_count == 1


async def test_keying_and_limits_no_header_override(public_mode):
    req = Request({"type": "http", "headers": [(b"x-forwarded-for", b"spoofed")], "client": ("192.0.2.1", 1)})
    await demo.enforce_public_demo(GatewayRequest(prompt="test"), req)
    args = public_mode.eval.await_args.args
    assert args[0:2] == (demo.RESERVE, 3)
    assert args[2:4] == ("nexusllm:{public-demo}:v1:day", "nexusllm:{public-demo}:v1:minute")
    assert "spoofed" not in args[4] and "192.0.2.1" not in args[4]
    assert args[5:] == (settings.DEMO_DAILY_REQUESTS, 86400, settings.DEMO_MINUTE_REQUESTS, 60,
                        settings.DEMO_CLIENT_MINUTE_REQUESTS, 60)
    public_mode.eval.return_value = -1
    with pytest.raises(HTTPException) as error:
        await demo.enforce_public_demo(GatewayRequest(prompt="test"), req)
    assert error.value.status_code == 503


async def test_chunked_body_limit_mounted(monkeypatch, tmp_path, public_mode):
    handler = AsyncMock(return_value=response_for("gemini"))
    monkeypatch.setattr(chat_module, "execute_chat", handler)
    app = packaged_app(monkeypatch, tmp_path)
    async def body():
        yield b'{"prompt":"'
        yield b"x" * demo.MAX_BODY_BYTES
        yield b'"}'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/gateway/api/v1/chat", content=body(), headers={"Content-Type":"application/json"})
        assert response.status_code == 413
        assert public_mode.eval.await_count == handler.await_count == 0
        ok = await client.post("/gateway/api/v1/chat", json={"prompt":"test"})
        assert ok.status_code == 200 and handler.await_count == 1


async def test_body_middleware_forwards_disconnect(public_mode):
    events = iter([
        {"type": "http.request", "body": b"first", "more_body": True},
        {"type": "http.request", "body": b"second", "more_body": False},
        {"type": "http.disconnect"},
    ])
    async def receive():
        return next(events)
    async def inner(scope, receive, send):
        assert (await receive())["body"] == b"firstsecond"
        assert (await receive())["type"] == "http.disconnect"
    scope = {"type": "http", "method": "POST", "path": "/api/v1/chat/stream"}
    await demo.PublicDemoBodyLimit(inner)(scope, receive, AsyncMock())
    async def disconnected():
        return {"type": "http.disconnect"}
    never = AsyncMock()
    await demo.PublicDemoBodyLimit(never)(scope, disconnected, AsyncMock())
    never.assert_not_awaited()


async def test_public_native_stream_through_packaged_app(monkeypatch, tmp_path, public_mode, fake_gateway, fake_logger):
    from app.providers.streaming import Delta

    async def stream(request):
        assert request.prompt == "public smoke"
        yield Delta(settings.GEMINI_MODEL, "Hello ")
        yield Delta(settings.GEMINI_MODEL, "demo")
        yield Delta(settings.GEMINI_MODEL, finish="stop", usage=(4, 2, 6))

    monkeypatch.setattr(fake_gateway.gemini, "stream", stream, raising=False)
    app = packaged_app(monkeypatch, tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        result = await client.post("/gateway/api/v1/chat/stream",
                                   json={"prompt": "public smoke", "provider": "gemini"})
        assert result.status_code == 200
        assert result.headers["content-type"].startswith("text/event-stream")
        assert '"type":"delta","text":"Hello "' in result.text
        assert '"type":"done"' in result.text
        assert public_mode.eval.await_count == fake_logger.await_count == 1
