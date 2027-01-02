"""Exercise real SQLAlchemy tenant rows and HTTP routes; provider/Redis I/O is simulated."""
import hashlib
from collections import defaultdict
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from redis.exceptions import RedisError
from sqlalchemy import select, event
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from app.api import tenants as routes, chat, openai_compat
from app.core.config import settings
from app.models.tenant import Tenant, TenantApiKey, TenantRequestLog
from app.services import tenant_access, tenant_usage
from app.core.database import Base

ADMIN = {"X-Nexus-Admin-Key": "test-admin-credential-" + "x" * 40}
ROOT = "/api/v1/admin/tenants"
CHAT = "/api/v1/tenant/chat"
USAGE = "/api/v1/tenant/usage"
PROMPT = {"prompt": "A tenant-specific test", "provider": "gemini", "use_cache": True}


def bearer(token):
    return {"Authorization": "Bearer " + token}


@pytest.fixture
async def system(monkeypatch, fake_gateway, fake_redis, fake_logger):
    monkeypatch.setattr(settings, "NEXUS_ADMIN_KEY", SecretStr(ADMIN["X-Nexus-Admin-Key"]))
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[Tenant.__table__, TenantApiKey.__table__, TenantRequestLog.__table__])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    for module in (routes, tenant_access, tenant_usage):
        monkeypatch.setattr(module, "AsyncSessionLocal", sessions)
    counts = defaultdict(int)
    cache = {}
    async def quota(_, nkeys, key, window):
        assert nkeys == 1 and window == 60
        counts[key] += 1
        return [counts[key], 60]
    async def read(key):
        return cache.get(key)
    async def write(key, value, **kwargs):
        cache[key] = value
        return True
    fake_redis.eval.side_effect = quota
    fake_redis.get.side_effect = read
    fake_redis.set.side_effect = write
    monkeypatch.setattr(tenant_access, "redis_client", fake_redis)
    app = FastAPI()
    app.include_router(routes.admin_router)
    app.include_router(routes.tenant_router)
    app.include_router(chat.router)
    app.include_router(openai_compat.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client, sessions, fake_gateway, fake_redis, fake_logger, cache
    await engine.dispose()


async def create(client, name="alpha", rpm=10):
    result = await client.post(ROOT, headers=ADMIN, json={"name": name, "rpm": rpm})
    assert result.status_code == 201, result.text
    return result.json()["id"]


async def issue(client, tenant, name="sdk"):
    result = await client.post(f"{ROOT}/{tenant}/keys", headers=ADMIN, json={"name": name})
    assert result.status_code == 201, result.text
    assert result.headers["cache-control"] == "no-store"
    return result.json()


async def test_admin_separate_and_feature_disabled(system, monkeypatch):
    client, *_ = system
    assert (await client.get(ROOT)).status_code == 401
    assert (await client.get(ROOT, headers=bearer("wrong"))).status_code == 401
    assert (await client.get(ROOT, headers=ADMIN)).json() == []
    monkeypatch.setattr(settings, "NEXUS_ADMIN_KEY", None)
    assert (await client.get(ROOT, headers=ADMIN)).status_code == 503
    assert (await client.get(USAGE, headers=bearer("wrong"))).status_code == 503


async def test_hash_and_one_time_secret(system):
    client, sessions, *_ = system
    tenant = await create(client)
    issued = await issue(client, tenant)
    token = issued["token"]
    assert token.startswith("nxl_") and len(token) == 47
    listed = await client.get(f"{ROOT}/{tenant}/keys", headers=ADMIN)
    # SQLite drops timezone info on reload; compare normalized timestamps.
    safe = listed.json()[0]
    original = issued["key"]
    assert safe["created_at"].removesuffix("Z") == original["created_at"].removesuffix("Z")
    assert {k:v for k,v in safe.items() if k != "created_at"} == {k:v for k,v in original.items() if k != "created_at"}
    assert token not in listed.text and "digest" not in listed.text
    async with sessions() as session:
        row = (await session.scalars(select(TenantApiKey))).one()
        assert row.key_digest == hashlib.sha256(token.encode()).hexdigest()
        assert row.prefix == token[:16]
        assert token not in str(row.__dict__)
    assert (await client.get(ROOT, headers=bearer(token))).status_code == 401


async def test_revocation_scope_disable_and_reenable(system):
    client, *_ = system
    a, b = await create(client), await create(client, "beta")
    first, second = await issue(client, a), await issue(client, a, "other")
    akey, bkey = first["key"]["id"], second["key"]["id"]
    ta, tb = bearer(first["token"]), bearer(second["token"])
    assert (await client.get(USAGE, headers=ta)).status_code == 200
    assert (await client.post(f"{ROOT}/{b}/keys/{akey}/revoke", headers=ADMIN)).status_code == 404
    disabled = await client.post(f"{ROOT}/{a}/settings", headers=ADMIN, json={"rpm": 10, "active": False})
    assert disabled.status_code == 200
    assert (await client.get(USAGE, headers=ta)).status_code == 401
    assert (await client.post(CHAT, headers=tb, json=PROMPT)).status_code == 401
    assert (await client.post(f"{ROOT}/{a}/keys", headers=ADMIN, json={"name": "no"})).status_code == 409
    assert (await client.post(f"{ROOT}/{a}/settings", headers=ADMIN, json={"rpm": 10, "active": True})).status_code == 200
    revoke_path = f"{ROOT}/{a}/keys/{akey}/revoke"
    first_revocation = await client.post(revoke_path, headers=ADMIN)
    assert first_revocation.status_code == 200
    again = await client.post(revoke_path, headers=ADMIN)
    # SQLite returns timezone-naive datetimes on reload; compare wall-clock representation.
    assert again.json()["revoked_at"].removesuffix("Z") == first_revocation.json()["revoked_at"].removesuffix("Z")
    assert (await client.get(USAGE, headers=ta)).status_code == 401
    assert (await client.get(USAGE, headers=tb)).status_code == 200
    assert bkey != akey


async def test_isolated_cache_quota_usage_and_demo(system):
    client, sessions, gateway, redis, demo_log, cache = system
    a, b = await create(client, rpm=2), await create(client, "beta")
    ka, ka2, kb = [bearer(row["token"]) for row in [await issue(client, a), await issue(client, a), await issue(client, b)]]
    r1 = await client.post(CHAT, headers=ka, json=PROMPT)
    assert r1.status_code == 200 and not r1.json()["cache_hit"]
    r2 = await client.post(CHAT, headers=ka2, json=PROMPT)
    assert r2.status_code == 200 and r2.json()["cache_hit"]
    blocked = await client.post(CHAT, headers=ka, json=PROMPT)
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "60"
    other = await client.post(CHAT, headers=kb, json=PROMPT)
    assert other.status_code == 200 and not other.json()["cache_hit"]
    demo = await client.post("/api/v1/chat", json=PROMPT)
    assert demo.status_code == 200 and not demo.json()["cache_hit"]
    assert gateway.gemini.generate.await_count == 3
    assert demo_log.await_count == 1
    assert len(cache) == 3
    assert any(key.startswith(f"nexusllm:tenant-cache:v1:{a}:") for key in cache)
    assert any(key.startswith(f"nexusllm:tenant-cache:v1:{b}:") for key in cache)
    assert any(key.startswith("nexusllm:cache:v1:") for key in cache)
    sa = (await client.get(USAGE, headers=ka2)).json()
    sb = (await client.get(USAGE, headers=kb)).json()
    assert (sa["requests"], sa["successful"], sa["cache_hits"], sa["rate_limited"]) == (3, 2, 1, 1)
    assert (sb["requests"], sb["successful"], sb["cache_hits"]) == (1, 1, 0)
    assert sa["tenant_id"] == a and sb["tenant_id"] == b
    async with sessions() as session:
        rows = (await session.scalars(select(TenantRequestLog))).all()
        assert len(rows) == 4
        assert all(PROMPT["prompt"] not in str(row.__dict__) for row in rows)


async def test_reject_invalid_and_tenant_override(system):
    client, *_ = system
    a = await create(client)
    token = bearer((await issue(client, a))["token"])
    for headers in ({}, bearer("invalid"), bearer(tenant_access.new_token())):
        result = await client.post(CHAT, headers=headers, json=PROMPT)
        assert result.status_code == 401
        assert result.headers["www-authenticate"] == "Bearer"
    assert (await client.post(CHAT, headers=token, json={**PROMPT, "tenant_id": str(uuid4())})).status_code == 422
    assert (await client.post(CHAT, headers=token, json={**PROMPT, "prompt": "x"*20001})).status_code == 422
    assert (await client.get(USAGE, headers=token, params={"days":31})).status_code == 422
    assert (await client.post(ROOT, headers=ADMIN, json={"name":"bad","rpm":121})).status_code == 422
    assert (await client.post(ROOT, headers=ADMIN, json={"name":"alpha"})).status_code == 409


async def test_dependencies_fail_closed(system, monkeypatch):
    client, _, gateway, redis, *_ = system
    token = bearer((await issue(client, await create(client)))["token"])
    redis.eval.side_effect = RedisError("test outage")
    assert (await client.post(CHAT, headers=token, json=PROMPT)).status_code == 503
    assert gateway.gemini.generate.await_count == 0
    from sqlalchemy.exc import OperationalError
    def unavailable():
        raise OperationalError("connection", {}, OSError("test outage"))
    monkeypatch.setattr(tenant_access, "AsyncSessionLocal", unavailable)
    assert (await client.post(CHAT, headers=token, json=PROMPT)).status_code == 503
    assert gateway.gemini.generate.await_count == 0


async def test_quota_stays_on_when_demo_limiter_disabled(system, monkeypatch):
    client, *_ = system
    token = bearer((await issue(client, await create(client, rpm=1)))["token"])
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    assert (await client.post(CHAT, headers=token, json=PROMPT)).status_code == 200
    assert (await client.post(CHAT, headers=token, json=PROMPT)).status_code == 429


async def test_admin_list_and_usage_pagination(system):
    client, *_ = system
    a = await create(client)
    b = await create(client, "beta")
    page_one = (await client.get(ROOT, headers=ADMIN, params={"limit": 1})).json()
    page_two = (await client.get(ROOT, headers=ADMIN, params={"limit": 1, "offset": 1})).json()
    assert {page_one[0]["id"], page_two[0]["id"]} == {a, b}
    first, second = await issue(client, a), await issue(client, a)
    await issue(client, b)
    assert len((await client.get(f"{ROOT}/{a}/keys", headers=ADMIN)).json()) == 2
    page_one = (await client.get(f"{ROOT}/{a}/keys", headers=ADMIN, params={"limit": 1})).json()
    page_two = (await client.get(f"{ROOT}/{a}/keys", headers=ADMIN, params={"limit": 1, "offset": 1})).json()
    assert {page_one[0]["id"], page_two[0]["id"]} == {first["key"]["id"], second["key"]["id"]}
    assert (await client.post(CHAT, headers=bearer(first["token"]), json=PROMPT)).status_code == 200
    a_usage = (await client.get(f"{ROOT}/{a}/usage", headers=ADMIN)).json()
    b_usage = (await client.get(f"{ROOT}/{b}/usage", headers=ADMIN)).json()
    assert a_usage["reported_tokens"] == 30 and a_usage["unknown_cost_successes"] == 1
    assert b_usage["requests"] == 0
    assert (await client.get(f"{ROOT}/{uuid4()}/usage", headers=ADMIN)).status_code == 404


async def test_usage_write_failure_does_not_mask_response(system, monkeypatch):
    client, *_ = system
    token = bearer((await issue(client, await create(client)))["token"])
    def broken():
        raise OSError("synthetic persistence outage")
    monkeypatch.setattr(tenant_usage, "AsyncSessionLocal", broken)
    assert (await client.post(CHAT, headers=token, json=PROMPT)).status_code == 200
    assert (await client.get(USAGE, headers=token)).json()["requests"] == 0
    monkeypatch.setattr(routes, "AsyncSessionLocal", broken)
    assert (await client.get(ROOT, headers=ADMIN)).status_code == 503
