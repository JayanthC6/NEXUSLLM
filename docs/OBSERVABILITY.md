# NexusLLM Phase 6 — Opt-in gateway observability

Base: merged Phase 5B (`703c57c`). No database migration, frontend replacement, authentication change, or routing policy change is required. The original dashboard and `/api/v1/metrics` remain as-is. Normal Docker and hosted deployments leave the new instrumentation disabled.

## Architecture

```mermaid
flowchart LR
    Client --> Gateway[NexusLLM gateway]
    Gateway --> Redis[Redis cache and quota]
    Gateway --> Provider[Gemini / Groq]
    Gateway --> DB[(PostgreSQL usage logs)]
    Prometheus -->|scrape :9100| Gateway
    Gateway -->|OTLP HTTP traces| Tempo
    Grafana --> Prometheus
    Grafana --> Tempo
```

The gateway emits OpenTelemetry spans around its own work, not spans from inside model providers. One trace links the incoming request, cache/quota checks, provider attempts, first text, and usage persistence. Trace IDs are returned in `X-Nexus-Trace-Id` and correlated with a structured JSON summary in the gateway logs; `X-Nexus-Request-Id` is a separate generated correlation ID, not the database request ID. No incoming trace context or baggage is accepted. No schema migration or historical trace backfill is involved.

Prometheus scrapes a separate, unpublished process-local HTTP listener (not the public FastAPI app). Grafana provisions the Prometheus and Tempo data sources and a dashboard. OpenTelemetry exports directly to Tempo, without requiring a separate Collector. The batch exporter samples all requests when enabled; it uses a bounded queue and a limited network timeout. Delivery is best effort, not a durable audit log.

## Local Windows setup

From the project root, activate the backend virtual environment and install updated dependencies:

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
cd ..
```

Add a unique strong Grafana password to the **existing root** `.env` (not backend/.env). Generate it locally with `python -c "import secrets; print(secrets.token_urlsafe(24))"` and never share it. Do not replace existing PostgreSQL or web port settings.

```dotenv
NEXUS_GRAFANA_PASSWORD=replace_with_your_generated_secret
# Optional local port overrides if Windows reserves a default port:
# NEXUS_GRAFANA_PORT=3001
# NEXUS_PROMETHEUS_PORT=9091
```

Use both Compose files in the same order, every time you manage this stack:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.observability.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.observability.yml ps
```

Do not run plain `docker compose config` in a screen share; its output can expose interpolated secrets.

With the configured `NEXUS_WEB_PORT=8181`, open:

- NexusLLM: http://localhost:8181
- Prometheus scrape targets: http://localhost:9091/targets
- Grafana: http://localhost:3001 (username `admin`, password from root .env)
- Dashboard: http://localhost:3001/d/nexusllm-overview/

Grafana initializes its admin password on first launch; changing the environment variable afterward does not automatically reset the password stored in its data volume. If a port is unavailable, check Windows exclusions and active listeners, then change only the appropriate port override.

## Verification

1. Prometheus Targets: wait until job `nexusllm`, target `web:9100` is UP. Run `up{job="nexusllm"}` in the Prometheus query interface; it should be 1. This means scraping works, not that the providers are healthy.
2. After a successful scrape, open the LLM Playground. Select Gemini, streaming OFF, caching ON; use a fresh prompt and repeat it without changing settings. First request should be a cache miss, second a hit if the provider succeeds without fallback and cache is available.
3. Select Groq with streaming ON. Run a prompt until completion. Repeat a longer stream and use Stop before completion. Repeat for Gemini. Stay within provider and tenant limits; no real load test is required.
4. Check Grafana's provisioned dashboard. It may take two scrapes plus a few seconds for rates to appear. The dashboard defaults to Last 15 minutes.
5. Correlate an actual trace: open browser developer tools > Network, choose a completed chat request, open Response Headers and copy **X-Nexus-Trace-Id only**. Alternatively use `docker compose -f docker-compose.yml -f docker-compose.observability.yml logs --tail=100 web` and locate a `gateway_request` summary. Open Grafana Explore, select NexusLLM Tempo, choose trace ID query and paste that trace ID. Allow several seconds for the batch exporter. You should see the gateway span and nested stages/provider attempts. The console may expose authorization headers in developer tools; never share those screenshots.
6. If enabled during an interrupted stream, `nexus_requests_total{status="499"}` should increment. This is a recorded logical status, not an HTTP response sent to a disconnected client. An upstream failure after text may instead record 502, 503, 504 or 500 even though HTTP headers were 200.
7. Use Prometheus queries below or Grafana panels. Confirm the process gauge returns to zero when the requests end. Dashboard rate/percentile panels require sufficient samples and use approximate histogram percentiles.

```promql
sum by (status) (nexus_requests_total)
sum by (provider, outcome) (nexus_provider_attempts_total)
sum by (decision) (nexus_cache_decisions_total)
sum by (provider) (nexus_time_to_first_text_seconds_count)
sum(nexus_active_requests)
nexus_active_streams
```

## Signal definitions and limits

| Signal | Semantics |
|---|---|
| nexus_requests_total | Terminal logical status for four POST chat routes, including validation/auth errors reaching the gateway. Does not include health/UI/admin routes or failures rejected by an outer proxy/Basic-auth layer. |
| nexus_request_duration_seconds | Middleware wall time including response writes and usage-log cleanup, not client-observed latency. |
| nexus_provider_attempts_total | Provider attempt terminal result: success, error or cancelled. Multiple attempts may belong to one request. Skipped circuit calls are trace events; they are not provider attempts. |
| nexus_provider_attempt_duration_seconds | Wall time of one provider attempt; streaming includes the duration across yielded text, so not a pure provider-only service timing. |
| nexus_time_to_first_text_seconds | Gateway time from stream handler start to the first text delta, including quota and routing. Only observed streams that reach first text. |
| nexus_cache_decisions_total | Hit, miss or bypass at chat orchestration. A cache read failure can be a miss. Includes tenant decisions without changing previous console metrics. |
| nexus_fallbacks_total | Completed successful requests that used fallback; not attempted failovers. |
| nexus_reported_tokens_total | Known input/output counts on completed uncached requests only. No estimated counts for interrupted streams. |
| nexus_active_requests, nexus_active_streams | In-process gauges; streams count starts at stream handling, including quota and cleanup. |
| process_resident_memory_bytes | Gateway process RSS on Linux; not whole-stack resource use. |

Counters reset on gateway restart. These are single-process metrics; do not run multiple Uvicorn workers with the same exporter port. Dashboard numbers are not the existing synthetic benchmark results and do not establish production throughput, provider billing, production availability, or an external distributed trace. Scope of security: instrumentation does not attach prompt/output, API keys, authorization headers, raw URLs, tenant identifiers, or exception text/stack traces to new metrics, spans or JSON summaries. The existing application logs and provider integrations are unchanged and require their own review for public deployment.

The provided Docker overlay is for **local development only**. Grafana and Prometheus bind localhost, the trace ingest and metrics scrape ports are unpublished, and Grafana requires a password. Docker-network peers remain trusted; do not expose the metrics/OTLP ports, use these default settings for shared production systems, or enable this overlay in a public hosted deployment. Tempo local traces are ephemeral when its container is removed. Prometheus retains data for two days, and Grafana/Prometheus use named volumes. Tempo uses a 48-hour retention configuration while running.

## Stopping and returning to normal

To stop the entire opt-in stack while preserving named volumes:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml stop
```

To remove its containers and return to normal NexusLLM (without removing database volumes):

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml down
docker compose up -d
```

Do not use `down -v` unless deliberately resetting persistent application data.

## Troubleshooting

- `web` fails: check `docker compose -f docker-compose.yml -f docker-compose.observability.yml logs --tail=100 web`.
- Prometheus target DOWN: wait for the web container to start, confirm overlay was used, then check its logs.
- Tempo data source failure: check Tempo logs, and wait for readiness before producing test requests. Trace exports during a backend outage may be dropped.
- Grafana empty panels: send requests after Prometheus first scrapes; choose a time range containing the test requests. Thresholds are not SLOs. No data is not a success.
- Docker image/port errors: report exact error, without .env contents. Versions are pinned for local reproducibility; actual image pull and configuration startup still need validation on the target machine.

## References

- [OpenTelemetry Python manual instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/)
- [Grafana Tempo OTLP setup](https://grafana.com/docs/tempo/latest/set-up-for-tracing/instrument-send/set-up-collector/otel-collector/)
- [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)
- [Prometheus Python client](https://prometheus.github.io/client_python/)
