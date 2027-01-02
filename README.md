# NexusLLM · v1.0

**A resilient, multi-provider LLM gateway with intelligent routing, native streaming, tenant access, and a developer observability console.**

NexusLLM sits between applications and Gemini/Groq. It provides a unified gateway for generation, handles eligible upstream failures, and records operational metadata. It is a full-stack LLM infrastructure portfolio project, not a model-training project or a production SLA-backed service.

## Features

- **Multi-provider routing** — Gemini and Groq adapters, automatic routing, explicit provider preference, retry and fallback within shared deadlines.
- **Resilience** — circuit breaker (closed, open, half-open), controlled recovery probes, provider timeouts and retry eligibility. Streaming never switches providers after visible text has been emitted.
- **Native SSE streaming** — incremental text, time to first text, cancellation, partial-output retention, provider-reported finish reason and token usage.
- **Redis** — TTL response caching for eligible buffered requests, per-client and per-tenant rate limits, optional shared public-demo request caps.
- **PostgreSQL** — persisted request metadata, analytics, estimated cost reporting and isolated tenant usage; SQLAlchemy and Alembic migrations.
- **Tenant access** — administrator-issued, revocable API keys stored as digests; per-tenant quota and isolated usage. No public key registration.
- **OpenAI-compatible text API** — model aliases, chat completions, streaming and reported usage, usable through the Python SDK against the gateway.
- **Developer console** — eight routes, response details, request path, Markdown code copy, runnable request/SDK examples, correlation IDs, responsive navigation and light/dark/system themes.
- **Observability** — opt-in Prometheus, Grafana and OpenTelemetry/Tempo for gateway metrics, traces and structured correlation logs.
- **Deployment** — single Docker image serving React and FastAPI; optional passwordless, bounded public portfolio demo with protected administration.

## Architecture

```mermaid
flowchart LR
    Visitor["Developer console / Swagger"] --> Native["Native chat + SSE"]
    SDK["Client with tenant key"] --> Compat["OpenAI-compatible / tenant API"]
    Admin["Administrator"] --> Keys["Tenant/key management"]
    Native --> Quota["Redis admission / rate limits"]
    Compat --> Quota
    Quota --> Gateway["Async gateway"]
    Gateway --> Cache[("Redis response cache")]
    Gateway --> Routing["Routing / retry / circuit breaker"]
    Routing --> Gemini["Gemini"]
    Routing --> Groq["Groq"]
    Gateway --> DB[("PostgreSQL metadata")]
    Keys --> DB
    DB --> Analytics["Read-only analytics / console"]
    Gateway --> Metrics["Prometheus metrics"]
    Gateway --> Traces["OpenTelemetry → Tempo"]
    Metrics --> Grafana["Grafana"]
    Traces --> Grafana
```

Logical components, not an event-by-event trace. Streaming bypasses the response cache. Tenant and console authentication/usage are distinct. See [architecture](docs/architecture.md), [streaming](docs/STREAMING.md), and [observability](docs/OBSERVABILITY.md).

## Technology stack

| Layer | Technologies |
| --- | --- |
| Backend | Python, FastAPI, Pydantic, HTTPX, asyncio |
| Providers | Gemini, Groq |
| Caching and quotas | Redis |
| Persistence | PostgreSQL, SQLAlchemy, asyncpg, Alembic |
| UI | React, TypeScript, Vite, Tailwind CSS, TanStack Query, Axios, React Router, Lucide |
| Telemetry | Prometheus, Grafana, OpenTelemetry, Tempo |
| Packaging and CI | Docker Compose, GitHub Actions, pytest, Node test runner, ESLint |

## Run locally

Windows PowerShell. Install Docker Desktop, Git, Python 3.12+ and Node.js 22.18+ (Node is needed for separate frontend development and tests).

```powershell
git clone https://github.com/JayanthC6/NEXUSLLM.git NexusLLM
cd NexusLLM
```

If already cloned, use the existing project folder instead. If the files do not already exist, create root `.env` and `backend/.env` from their respective `.env.example`. Set the root PostgreSQL password and matching backend local password; supply your own Gemini/Groq keys. Set a strong independent `NEXUS_ADMIN_KEY` if tenant access is needed. **Never overwrite existing secrets or delete database volumes.**

```powershell
docker compose up --build -d
docker compose ps
```

The image builds React, applies Alembic migrations and serves the frontend/API together. The default console port is 5174; set `NEXUS_WEB_PORT=8181` in the root .env if necessary.

| Service | Local address |
| --- | --- |
| Developer console | http://localhost:5174 (or your configured port) |
| Swagger | http://localhost:5174/gateway/docs |
| Health probe | http://localhost:5174/healthz |
| PostgreSQL | 127.0.0.1:15433 |
| Redis | 127.0.0.1:6389 |

For Grafana/Prometheus/Tempo, follow [OBSERVABILITY.md](docs/OBSERVABILITY.md) and use the same two Compose files whenever managing that stack:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml up --build -d
```

Use `docker compose stop` (or the same two-file command with `stop`) to stop without deleting persisted data. See [DOCKER-SETUP.md](DOCKER-SETUP.md) for restart and separate development workflows.

## Developer console

| Page | What it demonstrates |
| --- | --- |
| Overview | KPIs, provider circuit state, routing visualization, recent requests |
| LLM Playground | Auto/explicit routing, buffered or streaming response, cache, latency, tokens, finish reason and developer examples |
| Providers | Configured models, circuit states, live and historical statistics |
| Live Monitoring | Gateway liveness and telemetry |
| Request Logs | Filtered, paginated request metadata and routing outcomes |
| Cost & Usage | Recorded provider tokens, estimated costs, missing-data coverage |
| API Keys | Administrator-only tenant creation, quotas, issuance/revocation and usage |
| Settings | Allowlisted runtime settings and appearance preferences |

API Documentation opens Swagger. [Developer experience](docs/DEVELOPER-EXPERIENCE.md) explains request/trace correlation and SDK examples.

## API reference

The combined image mounts the API under `/gateway`; the standalone FastAPI app uses the same routes without that prefix.

| Method | Relative API path | Purpose |
| --- | --- | --- |
| GET | `/`, `/health` | Version, demo mode/limits and liveness |
| POST | `/api/v1/chat` | Buffered console generation |
| POST | `/api/v1/chat/stream` | Native SSE generation |
| GET | `/api/v1/providers`, `/api/v1/circuits`, `/api/v1/metrics` | Provider, circuit and live metrics |
| GET | `/api/v1/analytics/{overview,providers,requests,timeseries,costs}` | Historical metadata |
| GET | `/api/v1/settings` | Filtered runtime configuration |
| GET/POST | `/api/v1/admin/tenants/...` | Administrator-key protected control plane |
| POST | `/api/v1/tenant/chat` | Tenant-authenticated generation |
| GET | `/api/v1/tenant/usage` | Tenant's own usage |
| GET | `/v1/models` | Tenant-authenticated model alias listing |
| POST | `/v1/chat/completions` | Tenant-authenticated OpenAI-compatible text completion |

The Swagger/OpenAPI schema describes exact fields. See [tenant access](docs/TENANT-ACCESS.md) and [OpenAI compatibility](docs/OPENAI-COMPAT.md).

Example console request (local or public demo; private hosted mode also requires Basic authentication):

```powershell
$body = @{
    prompt = "Explain API gateways in one sentence."
    provider = "auto"
    temperature = 0.2
    max_tokens = 128
    use_cache = $false
} | ConvertTo-Json

Invoke-RestMethod -Uri "http://localhost:5174/gateway/api/v1/chat" -Method POST -ContentType "application/json" -Body $body
```

This sends a real upstream request and can consume credits. Explicit provider selection is a preference, not strict pinning. Streaming bypasses the cache.

SDK example, using a tenant key issued in API Keys (activate the backend venv and install the dev requirements):

```powershell
cd backend
python examples/openai_stream_demo.py --model nexus-gemini
python examples/openai_stream_demo.py --model nexus-groq
```

The script prompts privately for the tenant key; it reads the local configured web port. The aliases are `nexus-auto`, `nexus-gemini`, and `nexus-groq`. Copying developer examples does not execute a request.

## Hosted demo and security

Normal hosted deployments require strong server-side Basic credentials with separate admin and tenant authentication. The optional public demo opens the documented console/read-only surfaces and enables both chat modes without a login, while protecting the admin API with its independent key and the tenant APIs with bearer authentication. The default shared demo budget is **30 admitted requests per 24-hour fixed window, 6/minute globally, and 3/minute per client; 2,000 prompt characters and 1,024 requested output tokens**. Both chat paths enforce these limits before upstream generation, including direct Swagger calls. Missing Redis fails closed.

**Before enabling public mode**, use a dedicated demo database, Redis and provider credentials, configure provider-side spending/quota controls, and use HTTPS. Visitors share demo-only analytics and may send prompts to the model providers. Do not submit sensitive data. Do not publish administrator keys or tenant keys. These limits bound admitted anonymous requests, not the exact monetary bill; retry/fallback attempts and upstream billing may differ. Quota windows depend on retained Redis counters. See [DEPLOYMENT.md](docs/DEPLOYMENT.md) for configuration, validation and the shutoff switch.

## Verification

Development evidence includes real Gemini/Groq calls, Redis cache miss/hit, fallback and circuit recovery, native SSE completion/cancellation, SDK demos for both providers, and matching structured logs, Prometheus metrics and Tempo traces from the local Docker stack.

Automated checks (run before merging):

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
cd ../frontend
npm ci
npm test
npm run lint
npm run build
```

The v1.0 package was verified in the development workspace with **238 passing backend tests, 95.38% scoped coverage, 16 passing frontend tests, clean ESLint and a successful TypeScript/Vite build**. The new public-mode tests include both chat routes, authenticated boundaries, over-limit rejection, body bounds, SSE and Redis failure behavior. The isolated PostgreSQL/Redis integration script exercises real Redis admission in CI; the release's Docker/hosted smoke checks must still be run. No real upstream calls are made by the automated tests.

See [testing](docs/testing.md), [release steps](docs/RELEASE.md), and [deployment](docs/DEPLOYMENT.md).

## Limitations

- Two providers, text chat only. The OpenAI-compatible API is a documented subset, not full API parity.
- Circuit states and live telemetry are single-process; no demonstrated distributed coordination or high-availability SLA.
- Persistence/telemetry, buffering and downstream network work can extend HTTP lifetime beyond the routing deadline.
- Cost estimates use configured pricing and known token usage, not the provider invoice. Interrupted, failed or retried upstream work may still be billed.
- Grafana/Prometheus/Tempo overlay is local-only; traces require enabled instrumentation. No production throughput or cost savings guarantee.
- Public demo is an intentionally small portfolio evaluation environment, not an unrestricted public LLM service. No billing system or public self-service registration.

## Author

Jayanth — [GitHub](https://github.com/JayanthC6)
