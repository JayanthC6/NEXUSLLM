"""Real Prometheus registry and in-memory OTel exporter; no provider calls."""
import asyncio
import json
import logging
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import generate_latest

from app.core import observability as obs
from app.core.config import settings
from app.main import app
from app.providers.streaming import Delta
from app.services.circuit_breaker import circuit_breaker_service
from tests.automated.helpers import http_error
from tests.automated.test_streaming import set_stream, frames

PATH = "/api/v1/chat"
STREAM = "/api/v1/chat/stream"
BODY = {"prompt": "private-prompt-sentinel", "provider": "gemini"}


@pytest.fixture
def telemetry(monkeypatch):
    exporter = InMemorySpanExporter()
    instance = obs.Telemetry(exporter, batch=False)
    monkeypatch.setattr(obs, "telemetry", instance)
    yield instance, exporter
    instance.shutdown()


@pytest.fixture
async def client(telemetry, fake_gateway, fake_redis, fake_logger):
    # Exercise the real mounted gateway rather than a standalone test router.
    web = FastAPI()
    web.mount("/gateway", app)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web),
                                 base_url="http://test/gateway") as client:
        yield client


def metric(instance, name, **labels):
    return instance.registry.get_sample_value(name, labels)


async def test_cache_counts_and_trace_correlation(client, fake_redis, fake_gateway, telemetry, caplog):
    instance, exporter = telemetry
    with caplog.at_level(logging.INFO, logger=obs.__name__):
        first = await client.post(PATH, json={**BODY,"use_cache":True})
        fake_redis.get.return_value = fake_redis.set.await_args.args[1]
        second = await client.post(PATH, json={**BODY,"use_cache":True})

    assert first.status_code == second.status_code == 200
    assert first.headers["x-nexus-trace-id"] != second.headers["x-nexus-trace-id"]
    root = next(s for s in exporter.get_finished_spans() if s.parent is None
                and format(s.context.trace_id,"032x") == first.headers["x-nexus-trace-id"])
    children = [s for s in exporter.get_finished_spans() if s.parent and s.parent.span_id == root.context.span_id]
    assert {s.name for s in children} == {"quota.check","cache.lookup","cache.store","provider.attempt","usage.persist"}
    assert root.attributes["nexus.request_id"] == first.headers["x-nexus-request-id"]
    assert root.attributes["nexus.logical_status"] == 200
    assert metric(instance,"nexus_cache_decisions_total",decision="hit") == 1
    assert metric(instance,"nexus_cache_decisions_total",decision="miss") == 1
    assert metric(instance,"nexus_requests_total",route="console",mode="buffered",status="200") == 2
    assert metric(instance,"nexus_provider_attempts_total",provider="gemini",mode="buffered",outcome="success") == 1
    assert metric(instance,"nexus_reported_tokens_total",provider="gemini",direction="input") == 10
    assert metric(instance,"nexus_active_requests",route="console") == 0
    assert fake_gateway.gemini.generate.await_count == 1
    logs = [json.loads(r.message) for r in caplog.records if r.name == obs.__name__]
    assert logs[0]["trace_id"] == first.headers["x-nexus-trace-id"]
    serialized = generate_latest(instance.registry).decode() + caplog.text + "".join(s.to_json() for s in exporter.get_finished_spans())
    assert BODY["prompt"] not in serialized and "test-only-gemini-key" not in serialized


async def test_fallback_quota_and_no_unknown_routes(client, fake_gateway, fake_redis, telemetry):
    instance, exporter = telemetry
    fake_gateway.gemini.generate.side_effect = http_error(429)
    success = await client.post(PATH, json=BODY)
    assert success.json()["fallback_used"]
    fake_redis.eval.return_value = [11,17]
    assert (await client.post(PATH,json=BODY)).status_code == 429
    assert (await client.get("/health")).status_code == 200
    assert (await client.post("/unknown-resource")).status_code == 404
    assert metric(instance,"nexus_fallbacks_total",mode="buffered",provider="groq") == 1
    assert metric(instance,"nexus_provider_attempts_total",provider="gemini",mode="buffered",outcome="error") == 1
    assert metric(instance,"nexus_requests_total",route="console",mode="buffered",status="429") == 1
    assert len([s for s in exporter.get_finished_spans() if s.parent is None]) == 2


@pytest.mark.parametrize("failure,logical_status",[(None,200),(TimeoutError("private-error"),504)])
async def test_stream_logical_status_ttft_and_tokens(client, fake_gateway, telemetry, failure, logical_status):
    instance, exporter = telemetry
    set_stream(fake_gateway.gemini,"gemini",after=failure)
    result = await client.post(STREAM,json=BODY)
    assert result.status_code == 200
    assert frames(result)[-1]["type"] == ("done" if failure is None else "error")
    root = next(s for s in exporter.get_finished_spans() if s.parent is None)
    assert root.attributes["http.response.status_code"] == 200
    assert root.attributes["nexus.logical_status"] == logical_status
    assert len([e for e in root.events if e.name == "first_text"]) == 1
    assert metric(instance,"nexus_time_to_first_text_seconds_count",provider="gemini") == 1
    assert metric(instance,"nexus_active_streams") == 0
    assert metric(instance,"nexus_requests_total",route="console_stream",mode="stream",status=str(logical_status)) == 1
    assert metric(instance,"nexus_provider_attempts_total",provider="gemini",mode="stream",outcome="error" if failure else "success") == 1
    assert metric(instance,"nexus_reported_tokens_total",provider="gemini",direction="output") == (None if failure else 2)
    assert "private-error" not in "".join(s.to_json() for s in exporter.get_finished_spans())


@pytest.mark.parametrize("after_text",[False,True])
async def test_disconnect_releases_inflight(telemetry, fake_gateway, fake_logger, after_text):
    instance, exporter = telemetry
    from app.api.streaming import NativeStreamResponse, StreamState
    from app.schemas.chat import GatewayRequest
    ready = asyncio.Event()

    async def stream(_):
        if after_text:
            yield Delta("model", "private-output")
        ready.set()
        await asyncio.sleep(10)

    fake_gateway.gemini.stream = stream

    async def handler(scope, receive, send):
        obs.set_mode("stream")
        await NativeStreamResponse(GatewayRequest(**BODY), None, StreamState(), False, False)(scope, receive, send)

    async def receive():
        await ready.wait()
        return {"type":"http.disconnect"}

    async def send(_):
        pass

    await asyncio.wait_for(obs.ObservabilityMiddleware(handler)(
        {"type":"http","method":"POST","path":STREAM}, receive, send), 1)
    assert metric(instance,"nexus_requests_total",route="console_stream",mode="stream",status="499") == 1
    assert metric(instance,"nexus_active_streams") == metric(instance,"nexus_active_requests",route="console_stream") == 0
    assert metric(instance,"nexus_provider_attempts_total",provider="gemini",mode="stream",outcome="cancelled") == 1
    assert metric(instance,"nexus_time_to_first_text_seconds_count",provider="gemini") == (1 if after_text else None)
    root = next(s for s in exporter.get_finished_spans() if s.parent is None)
    assert root.attributes["nexus.logical_status"] == 499
    assert ("http.response.status_code" in root.attributes) == after_text
    assert obs.current.get() is None


async def test_circuit_skip_event(client, fake_gateway, telemetry):
    instance, exporter = telemetry
    circuit_breaker_service.get_breaker("gemini").open_circuit()
    assert (await client.post(PATH,json=BODY)).json()["provider"] == "groq"
    root = next(s for s in exporter.get_finished_spans() if s.parent is None)
    assert any(e.name == "circuit.skip" for e in root.events)


async def test_disabled_lifecycle_and_headers(monkeypatch, fake_gateway, fake_redis, fake_logger):
    monkeypatch.delenv("NEXUS_OBSERVABILITY",raising=False)
    monkeypatch.setattr(obs,"telemetry",None)
    obs.start_observability()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        result=await client.post(PATH,json=BODY)
    assert result.status_code == 200 and "x-nexus-trace-id" not in result.headers
    await obs.stop_observability()


async def test_enabled_lifecycle(monkeypatch):
    server=AsyncMock()
    server.shutdown=lambda: None
    server.server_close=lambda: None
    thread=AsyncMock()
    thread.join=lambda timeout: None
    monkeypatch.setenv("NEXUS_OBSERVABILITY","1")
    monkeypatch.delenv("NEXUS_OTLP_TRACES_URL",raising=False)
    monkeypatch.setattr(obs,"start_http_server",lambda *a,**kw:(server,thread))
    obs.start_observability()
    assert obs.telemetry.server == (server,thread)
    await obs.stop_observability()
    assert obs.telemetry is None


# Exercise actual auth dependencies and tenant usage with the existing SQLite
# fixture; the requests below enter the real observability middleware.
from tests.automated.test_tenant_access import system, create, issue, bearer
from tests.automated.test_openai_compat import BODY as SDK_BODY, COMPLETIONS


async def test_openai_auth_and_tenant_stream(client, system, telemetry):
    instance, exporter = telemetry
    setup_client, _, gateway, *_ = system
    key = await issue(setup_client, await create(setup_client))
    headers = bearer(key["token"])
    assert (await client.post(COMPLETIONS, json=SDK_BODY)).status_code == 401
    set_stream(gateway.gemini, "gemini")
    response = await client.post(COMPLETIONS, headers=headers, json={**SDK_BODY, "stream": True})
    assert response.status_code == 200 and frames(response)[-1] == "[DONE]"
    assert metric(instance, "nexus_requests_total", route="openai", mode="unclassified", status="401") == 1
    assert metric(instance, "nexus_requests_total", route="openai", mode="stream", status="200") == 1
    assert key["token"] not in "".join(s.to_json() for s in exporter.get_finished_spans())


async def test_real_otlp_and_prometheus_loopback(monkeypatch, fake_gateway, fake_redis, fake_logger):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from urllib.request import urlopen
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
        ExportTraceServiceRequest, ExportTraceServiceResponse,
    )

    collected = []
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            collected.append((self.path, ExportTraceServiceRequest.FromString(body)))
            response = ExportTraceServiceResponse().SerializeToString()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-protobuf")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)
        def log_message(self, *args):
            pass

    receiver = ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    thread = Thread(target=receiver.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("NEXUS_OBSERVABILITY", "1")
    monkeypatch.setenv("NEXUS_METRICS_PORT", "0")
    monkeypatch.setenv("NEXUS_METRICS_BIND", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("NEXUS_OTLP_TRACES_URL", f"http://127.0.0.1:{receiver.server_port}/v1/traces")
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_COMPRESSION", raising=False)
    try:
        obs.start_observability()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            result = await client.post(PATH, json=BODY)
        assert result.status_code == 200
        assert await asyncio.to_thread(obs.telemetry.provider.force_flush, timeout_millis=5000)
        assert collected and all(path=="/v1/traces" for path,_ in collected)
        spans = [span for _, payload in collected for resource in payload.resource_spans
                 for scope in resource.scope_spans for span in scope.spans]
        assert any(span.name=="gateway.console" and span.trace_id.hex()==result.headers["x-nexus-trace-id"] for span in spans)
        port = obs.telemetry.server[0].server_port
        def scrape():
            with urlopen(f"http://127.0.0.1:{port}/metrics",timeout=3) as response:
                return response.read().decode()
        exposition = await asyncio.to_thread(scrape)
        assert 'nexus_requests_total{mode="buffered",route="console",status="200"} 1.0' in exposition
        assert BODY["prompt"] not in exposition
    finally:
        await obs.stop_observability()
        await asyncio.to_thread(receiver.shutdown)
        receiver.server_close()
        thread.join(2)
