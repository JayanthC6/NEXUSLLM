"""Opt-in single-process metrics, sanitized spans and trace-correlated logs.

Metrics are served on a separate, unpublished port, never on the public API.
No input, output, credentials, tenant identifiers or unbounded URL labels.
"""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
import logging
import os
import time
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from opentelemetry.trace import Status, StatusCode, SpanKind
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server
from prometheus_client import GCCollector, ProcessCollector, PlatformCollector

logger = logging.getLogger(__name__)
BUCKETS = (.005, .01, .025, .05, .1, .25, .5, 1, 2, 4, 8, 15, 30, 60, 90)
ROUTES = {
    "/api/v1/chat": "console",
    "/api/v1/chat/stream": "console_stream",
    "/api/v1/tenant/chat": "tenant",
    "/v1/chat/completions": "openai",
}


def provider_label(value):
    return value if value in ("gemini", "groq", "auto") else "none"


class Telemetry:
    def __init__(self, exporter=None, *, batch=True):
        self.registry = CollectorRegistry()
        GCCollector(registry=self.registry)
        PlatformCollector(registry=self.registry)
        ProcessCollector(registry=self.registry)
        self.requests = Counter("nexus_requests_total", "Chat requests by terminal logical status",
                                ["route", "mode", "status"], registry=self.registry)
        self.duration = Histogram("nexus_request_duration_seconds", "ASGI chat request lifetime including send and logging",
                                  ["route", "mode"], buckets=BUCKETS, registry=self.registry)
        self.inflight = Gauge("nexus_active_requests", "Chat requests currently in progress",
                              ["route"], registry=self.registry)
        self.streams = Gauge("nexus_active_streams", "Streaming requests including quota check and cleanup",
                             registry=self.registry)
        self.ttft = Histogram("nexus_time_to_first_text_seconds", "Gateway time to first text (including quota and routing)",
                             ["provider"], buckets=BUCKETS, registry=self.registry)
        self.cache = Counter("nexus_cache_decisions_total", "Cache hit, miss or bypass decisions",
                             ["decision"], registry=self.registry)
        self.attempts = Counter("nexus_provider_attempts_total", "Provider attempts by terminal result",
                                ["provider", "mode", "outcome"], registry=self.registry)
        self.attempt_duration = Histogram("nexus_provider_attempt_duration_seconds", "Provider attempt lifetime",
                                         ["provider", "mode"], buckets=BUCKETS, registry=self.registry)
        self.fallbacks = Counter("nexus_fallbacks_total", "Successful requests routed to a fallback provider",
                                 ["mode", "provider"], registry=self.registry)
        self.reported_tokens = Counter("nexus_reported_tokens_total", "Provider-reported tokens on completed requests",
                                       ["provider", "direction"], registry=self.registry)
        self.provider = TracerProvider(resource=Resource({"service.name": "nexusllm"}), sampler=ALWAYS_ON)
        if exporter is not None:
            processor = BatchSpanProcessor(exporter, max_queue_size=512, max_export_batch_size=128) if batch else SimpleSpanProcessor(exporter)
            self.provider.add_span_processor(processor)
        self.tracer = self.provider.get_tracer("nexusllm.gateway")
        self.server = None

    def shutdown(self):
        if self.server:
            server, thread = self.server
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.provider.shutdown()


telemetry = None


def start_observability():
    """Call once per running app lifespan; disabled unless explicitly enabled."""
    global telemetry
    if os.getenv("NEXUS_OBSERVABILITY", "").lower() not in ("1", "true", "yes"):
        return
    # Explicit trace exporter, no automatic HTTP instrumentation (which could
    # capture upstream URLs containing provider credentials).
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    endpoint = os.getenv("NEXUS_OTLP_TRACES_URL")
    instance = Telemetry(OTLPSpanExporter(endpoint=endpoint, timeout=3) if endpoint else None)
    try:
        instance.server = start_http_server(
            int(os.getenv("NEXUS_METRICS_PORT", "9100")),
            addr=os.getenv("NEXUS_METRICS_BIND", "127.0.0.1"),
            registry=instance.registry,
        )
    except Exception:
        instance.shutdown()
        raise
    telemetry = instance
    logger.info("Opt-in observability initialized")


async def stop_observability():
    global telemetry
    instance, telemetry = telemetry, None
    if instance is not None:
        await asyncio.to_thread(instance.shutdown)


@dataclass
class Observation:
    telemetry: Telemetry
    span: trace.Span
    request_id: str
    route: str
    mode: str
    status: int | None = None
    stream_active: bool = False
    provider: str = "none"


current: ContextVar[Observation | None] = ContextVar("nexus_observation", default=None)


def set_mode(mode):
    obs = current.get()
    if obs is None:
        return
    obs.mode = mode
    if mode == "stream" and not obs.stream_active:
        obs.stream_active = True
        obs.telemetry.streams.inc()


def cache_decision(decision):
    obs = current.get()
    if obs is not None:
        obs.span.set_attribute("nexus.cache", decision)
        obs.telemetry.cache.labels(decision).inc()


def circuit_skip(provider):
    obs = current.get()
    if obs is not None:
        obs.span.add_event("circuit.skip", {"nexus.provider": provider_label(provider)})


def first_text(provider, milliseconds):
    obs = current.get()
    if obs is not None and milliseconds is not None:
        obs.provider = provider_label(provider)
        obs.telemetry.ttft.labels(obs.provider).observe(milliseconds / 1000)
        obs.span.add_event("first_text", {"nexus.ttft_ms": milliseconds, "nexus.provider": obs.provider})


def complete(status, response):
    obs = current.get()
    if obs is None:
        return
    obs.status = status
    if response is None:
        return
    obs.provider = provider_label(response.provider)
    obs.span.set_attribute("nexus.retry_count", response.retry_count)
    obs.span.set_attribute("nexus.fallback", response.fallback_used)
    if 200 <= status < 300:
        if response.fallback_used:
            obs.telemetry.fallbacks.labels(obs.mode, obs.provider).inc()
        if not response.cache_hit:
            for direction, value in (("input", response.input_tokens), ("output", response.output_tokens)):
                if value is not None and value >= 0:
                    obs.telemetry.reported_tokens.labels(obs.provider, direction).inc(value)


@contextmanager
def stage(name):
    obs = current.get()
    if obs is None:
        yield
        return
    # Exception messages and stack traces may contain prompts or headers.
    with obs.telemetry.tracer.start_as_current_span(
        name, record_exception=False, set_status_on_exception=False
    ) as span:
        try:
            yield
        except BaseException:
            span.set_status(Status(StatusCode.ERROR))
            raise


class Attempt:
    """Explicit span lifetime (safe across async-generator yields)."""
    def __init__(self, obs, provider, mode, number):
        self.obs = obs
        self.provider = provider_label(provider)
        self.mode = mode
        self.started = time.perf_counter()
        self.span = obs.telemetry.tracer.start_span(
            "provider.attempt", kind=SpanKind.CLIENT,
            attributes={"nexus.provider": self.provider, "nexus.mode": mode, "nexus.attempt": number},
        )

    def finish(self, outcome):
        if self.span is None:
            return
        span, self.span = self.span, None
        span.set_attribute("nexus.outcome", outcome)
        if outcome == "error":
            span.set_status(Status(StatusCode.ERROR))
        span.end()
        self.obs.telemetry.attempts.labels(self.provider, self.mode, outcome).inc()
        self.obs.telemetry.attempt_duration.labels(self.provider, self.mode).observe(time.perf_counter() - self.started)


def begin_attempt(provider, mode, number):
    obs = current.get()
    return Attempt(obs, provider, mode, number) if obs is not None else None


def finish_attempt(attempt, outcome):
    if attempt is not None:
        attempt.finish(outcome)


class ObservabilityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        registry = telemetry
        path = scope.get("path", "")
        root = scope.get("root_path", "")
        if root and path.startswith(root + "/"):
            path = path[len(root):]
        route = ROUTES.get(path)
        if registry is None or scope["type"] != "http" or scope.get("method") != "POST" or not route:
            return await self.app(scope, receive, send)

        started = time.perf_counter()
        http_status = None
        with registry.tracer.start_as_current_span(
            "gateway." + route, context=Context(), kind=SpanKind.SERVER,
            attributes={"nexus.route": route}, record_exception=False, set_status_on_exception=False,
        ) as span:
            obs = Observation(registry, span, uuid4().hex, route,
                              "stream" if route == "console_stream" else "unclassified" if route == "openai" else "buffered")
            trace_id = format(span.get_span_context().trace_id, "032x")
            token = current.set(obs)
            registry.inflight.labels(route).inc()

            async def wrapped_send(message):
                nonlocal http_status
                if message["type"] == "http.response.start":
                    http_status = message["status"]
                    headers = [(k, v) for k, v in message.get("headers", []) if k.lower() not in (b"x-nexus-trace-id", b"x-nexus-request-id")]
                    headers.extend([(b"x-nexus-trace-id", trace_id.encode()), (b"x-nexus-request-id", obs.request_id.encode())])
                    message = {**message, "headers": headers}
                await send(message)

            try:
                await self.app(scope, receive, wrapped_send)
            except asyncio.CancelledError:
                obs.status = 499
                raise
            except BaseException:
                obs.status = 500
                raise
            finally:
                status = obs.status if obs.status is not None else (http_status or 500)
                duration = time.perf_counter() - started
                registry.inflight.labels(route).dec()
                if obs.stream_active:
                    registry.streams.dec()
                # HTTP status codes are bounded; no dynamic exception labels.
                label = str(status) if 100 <= status <= 599 else "other"
                registry.requests.labels(route, obs.mode, label).inc()
                registry.duration.labels(route, obs.mode).observe(duration)
                span.set_attributes({"nexus.logical_status": status,
                                     "nexus.mode": obs.mode, "nexus.provider": obs.provider,
                                     "nexus.request_id": obs.request_id})
                if http_status is not None:
                    span.set_attribute("http.response.status_code", http_status)
                if status >= 500:
                    span.set_status(Status(StatusCode.ERROR))
                logger.info(json.dumps({"event": "gateway_request", "trace_id": trace_id,
                                        "request_id": obs.request_id, "route": route, "mode": obs.mode,
                                        "provider": obs.provider, "logical_status": status,
                                        "duration_ms": round(duration * 1000, 2)}, separators=(",", ":")))
                current.reset(token)
