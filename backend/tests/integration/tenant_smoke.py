"""Real PostgreSQL + Redis + packaged app, simulated provider only.

Run only against an isolated, migrated integration database, never production.
"""
import asyncio
import base64
import os
import uuid
from unittest.mock import AsyncMock

if os.environ.get("NEXUS_INTEGRATION_TEST") != "1" or os.environ.get("DB_NAME") != "nexusllm_integration":
    raise SystemExit("Refusing to run outside the isolated integration database")

import httpx
from sqlalchemy import select, text
from app.core.config import settings
from app.core.database import AsyncSessionLocal, close_database
from app.core.redis_client import redis_client
from app.models.tenant import TenantApiKey
from app.schemas.chat import ChatResponse
from app.providers.streaming import Delta
from app.services.gateway import gateway_service
from app.web import app, DEMO_PASSWORD, DEMO_USERNAME


async def main():
    assert DEMO_PASSWORD, "Test requires hosted Basic authentication"
    await redis_client.ping()
    async with AsyncSessionLocal() as session:
        assert (await session.scalar(text("SELECT version_num FROM alembic_version"))) == "b06e41d5f920"
    async def simulated_generate(**kwargs):
        return ChatResponse(provider="gemini", model=settings.GEMINI_MODEL,
                            content="Simulated provider response", latency_ms=80,
                            input_tokens=10, output_tokens=20, total_tokens=30, finish_reason="stop")
    async def simulated_stream(request):
        yield Delta(settings.GEMINI_MODEL, "Simulated ")
        yield Delta(settings.GEMINI_MODEL, "stream")
        yield Delta(settings.GEMINI_MODEL, finish="stop", usage=(10, 20, 30))

    original_stream = gateway_service.providers["gemini"].stream
    gateway_service.providers["gemini"].stream = simulated_stream
    original = gateway_service.generate
    gateway_service.generate = AsyncMock(side_effect=simulated_generate)
    basic = "Basic " + base64.b64encode(f"{DEMO_USERNAME}:{DEMO_PASSWORD}".encode()).decode()
    admin = {"Authorization": basic, "X-Nexus-Admin-Key": settings.NEXUS_ADMIN_KEY.get_secret_value()}
    root = "/gateway/api/v1/admin/tenants"
    chat = "/gateway/api/v1/tenant/chat"
    usage = "/gateway/api/v1/tenant/usage"
    prompt = {"prompt": "Synthetic integration " + uuid.uuid4().hex, "provider": "gemini", "use_cache": True}
    def auth(token):
        return {"Authorization": "Bearer " + token}
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/")).status_code == 401
            assert (await client.get("/healthz")).status_code == 200
            assert (await client.get(root, headers={"Authorization": basic})).status_code == 401
            assert (await client.get(root, headers={"X-Nexus-Admin-Key": admin["X-Nexus-Admin-Key"]})).status_code == 401
            invalid = await client.post(chat, json=prompt)
            assert invalid.status_code == 401 and invalid.headers["www-authenticate"] == "Bearer"
            async def make_tenant(rpm):
                result = await client.post(root, headers=admin, json={"name": "smoke-" + uuid.uuid4().hex, "rpm": rpm})
                assert result.status_code == 201, result.text
                return result.json()["id"]
            async def make_key(tenant):
                result = await client.post(f"{root}/{tenant}/keys", headers=admin, json={"name":"integration"})
                assert result.status_code == 201 and result.headers["cache-control"].endswith("no-store")
                return result.json()
            a, b = await make_tenant(2), await make_tenant(10)
            ka, ka2, kb = await make_key(a), await make_key(a), await make_key(b)
            async with AsyncSessionLocal() as session:
                row = (await session.scalars(select(TenantApiKey).where(TenantApiKey.id == uuid.UUID(ka["key"]["id"])))).one()
                assert row.key_digest != ka["token"] and len(row.key_digest) == 64
            first = await client.post(chat, headers=auth(ka["token"]), json=prompt)
            second = await client.post(chat, headers=auth(ka2["token"]), json=prompt)
            assert first.status_code == 200 and not first.json()["cache_hit"]
            assert second.status_code == 200 and second.json()["cache_hit"]
            blocked = await client.post(chat, headers=auth(ka["token"]), json=prompt)
            assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0
            outsider = await client.post(chat, headers=auth(kb["token"]), json=prompt)
            assert outsider.status_code == 200 and not outsider.json()["cache_hit"]
            assert gateway_service.generate.await_count == 2
            a_usage = (await client.get(usage, headers=auth(ka["token"]))).json()
            b_usage = (await client.get(usage, headers=auth(kb["token"]))).json()
            assert (a_usage["requests"], a_usage["cache_hits"], a_usage["rate_limited"]) == (3, 1, 1)
            assert (b_usage["requests"], b_usage["cache_hits"]) == (1, 0)
            assert a_usage["tenant_id"] == a and b_usage["tenant_id"] == b
            assert (await client.post(f"{root}/{b}/keys/{ka['key']['id']}/revoke", headers=admin)).status_code == 404
            assert (await client.post(f"{root}/{a}/keys/{ka['key']['id']}/revoke", headers=admin)).status_code == 200
            assert (await client.get(usage, headers=auth(ka["token"]))).status_code == 401
            assert (await client.get(usage, headers=auth(ka2["token"]))).status_code == 200
            assert (await client.post(f"{root}/{a}/settings", headers=admin, json={"rpm":2,"active":False})).status_code == 200
            assert (await client.get(usage, headers=auth(ka2["token"]))).status_code == 401
            # A fresh tenant with two keys and one shared request slot:
            c = await make_tenant(1)
            kc1, kc2 = await make_key(c), await make_key(c)
            parallel = await asyncio.gather(
                client.post(chat, headers=auth(kc1["token"]), json=prompt),
                client.post(chat, headers=auth(kc2["token"]), json=prompt),
            )
            assert sorted(response.status_code for response in parallel) == [200, 429]
            assert (await client.get("/gateway/api/v1/metrics", headers=auth(kb["token"]))).status_code == 401
            assert (await client.get("/gateway/api/v1/metrics", headers={"Authorization": basic})).status_code == 200
            # Compatibility routes bypass only the console Basic-auth wall.
            models = "/gateway/v1/models"
            completions = "/gateway/v1/chat/completions"
            body = {"model": "nexus-gemini", "messages": [{"role": "user", "content": "integration"}]}
            assert (await client.get(models)).status_code == 401
            assert (await client.get(models, headers=admin)).status_code == 401
            assert (await client.post(completions, json=body)).status_code == 401
            d = await make_tenant(1)
            kd = await make_key(d)
            headers = auth(kd["token"])
            listed = await client.get(models, headers=headers)
            assert listed.status_code == 200 and listed.json()["object"] == "list"
            answer = await client.post(completions, headers=headers, json=body)
            assert answer.status_code == 200
            assert answer.json()["choices"][0]["message"]["content"] == "Simulated provider response"
            assert answer.json()["choices"][0]["finish_reason"] == "stop"
            assert answer.json()["usage"]["total_tokens"] == 30
            assert answer.headers["x-nexus-provider"] == "gemini"
            assert (await client.post(chat, headers=headers, json=prompt)).status_code == 429
            assert (await client.get(usage, headers=headers)).json()["requests"] == 2
            assert (await client.post(f"{root}/{d}/keys/{kd['key']['id']}/revoke", headers=admin)).status_code == 200
            assert (await client.get(models, headers=headers)).status_code == 401
            # Native streaming through the same hosted mount, real Redis and PostgreSQL.
            e = await make_tenant(1)
            ke = await make_key(e)
            stream_body = {**body, "stream": True, "stream_options": {"include_usage": True}}
            streamed = await client.post(completions, headers=auth(ke["token"]), json=stream_body)
            assert streamed.status_code == 200 and streamed.headers["content-type"].startswith("text/event-stream")
            assert streamed.headers["x-nexus-provider"] == "gemini"
            assert '"content":"Simulated "' in streamed.text and '"content":"stream"' in streamed.text
            assert "data: [DONE]" in streamed.text
            assert (await client.post(completions, headers=auth(ke["token"]), json=stream_body)).status_code == 429
            stream_usage = (await client.get(usage, headers=auth(ke["token"]))).json()
            assert (stream_usage["requests"], stream_usage["reported_tokens"], stream_usage["rate_limited"]) == (2, 30, 1)
            demo_stream = "/gateway/api/v1/chat/stream"
            assert (await client.post(demo_stream, json={"prompt":"integration"})).status_code == 401
            assert (await client.post(demo_stream, headers=auth(ke["token"]), json={"prompt":"integration"})).status_code == 401
            console = await client.post(demo_stream, headers={"Authorization":basic}, json={"prompt":"integration","provider":"gemini"})
            assert console.status_code == 200 and '"type":"done"' in console.text
            # Enable only within this isolated integration process. Exercise both
            # console routes and verify the real atomic Redis quota across clients.
            settings.NEXUS_PUBLIC_DEMO = True
            settings.DEMO_DAILY_REQUESTS = 3
            settings.DEMO_MINUTE_REQUESTS = 3
            settings.DEMO_CLIENT_MINUTE_REQUESTS = 1
            try:
                assert (await client.get("/")).status_code == 200
                assert (await client.get(root)).status_code == 401
                assert (await client.get(root, headers={"X-Nexus-Admin-Key": admin["X-Nexus-Admin-Key"]})).status_code == 200
                assert (await client.get(models)).status_code == 401
                streamed_public = await client.post(demo_stream, json={"prompt":"public integration","provider":"gemini"})
                assert streamed_public.status_code == 200 and '"type":"done"' in streamed_public.text
                too_many = await client.post(demo_stream, json={"prompt":"public integration","provider":"gemini"})
                assert too_many.status_code == 429 and int(too_many.headers["retry-after"]) > 0

                async def distinct_client(index):
                    transport = httpx.ASGITransport(app=app, client=(f"192.0.2.{index}", 12345))
                    async with httpx.AsyncClient(transport=transport, base_url="http://test") as other:
                        return await other.post("/gateway/api/v1/chat", json={"prompt":"public integration","provider":"gemini"})

                results = await asyncio.gather(*(distinct_client(i) for i in range(1, 9)))
                assert sorted(r.status_code for r in results) == [200, 200] + [429]*6
                assert int(await redis_client.get("nexusllm:{public-demo}:v1:day")) == 3
                assert 0 < await redis_client.ttl("nexusllm:{public-demo}:v1:day") <= 86400
            finally:
                settings.NEXUS_PUBLIC_DEMO = False
            print("PASS: migration, real Redis quota/cache, PostgreSQL usage, revocation, tenant isolation, hosted authentication boundary, OpenAI-compatible routes, native streaming, public demo quota")
    finally:
        gateway_service.providers["gemini"].stream = original_stream
        gateway_service.generate = original
        await redis_client.aclose()
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
