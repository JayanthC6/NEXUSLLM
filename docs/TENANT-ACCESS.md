# NexusLLM v0.4 — Tenant access and accounting

## What changes

The existing demo API, Playground and historical analytics remain compatible. The new control plane uses a separate administrator key. Client applications use independently revocable, tenant-owned bearer tokens.

```mermaid
flowchart LR
  Admin[Administrator console] -->|X-Nexus-Admin-Key| Control[Admin API]
  Control --> PG[(PostgreSQL: tenants and key hashes)]
  Client[Client application] -->|Bearer token| Auth[Authenticate key and tenant]
  Auth --> PG
  Auth --> Quota[Atomic per-tenant request quota]
  Quota --> Redis[(Redis)]
  Quota --> Cache[Namespaced response cache]
  Cache --> Redis
  Cache --> Gateway[Existing routing / retry / circuit breaker]
  Gateway --> Gemini
  Gateway --> Groq
  Cache --> Usage[Best-effort tenant request metadata]
  Gateway --> Usage
  Usage --> PG
```

- Keys are generated with 256 bits of randomness, shown once, stored as SHA-256 digests and a limited display prefix, and looked up on every request. Revocation and disabling a tenant apply to requests authenticated after the committed change; in-flight work can complete.
- The key determines the tenant. Clients cannot override its ID in the chat request. API key names, quota and usage use authenticated administration routes. A composite foreign key also enforces key ownership in request-log rows.
- Quotas are 1–120 chat requests per tenant per 60-second fixed window, starting with the first request. All keys share one atomic Redis counter; cached and failed chat requests still consume quota. Redis errors fail closed. The window can allow boundary bursts; it is not a sliding-window or token budget.
- A tenant-specific namespace separates explicit-provider cached responses from every other tenant and the existing demo. Tenant cache statistics and SQL request logs do not pollute the demo cache counters or historical demo logs. Provider routing metrics and circuit breakers remain shared, reflecting shared upstream capacity.
- Usage reports authenticated, schema-valid chat requests whose metadata was successfully recorded, including rate-limited and failed requests. No prompt or response body is stored in tenant SQL logs. Redis response caching still stores generated content for its configured TTL; avoid caching sensitive content.
- Cost is the sum of known response-level estimates in USD (the console uses the existing display-currency preference and reference rate when available); unknown-cost successes are reported separately. Failed provider attempts may incur costs not represented here. This is operational telemetry, not a reliable billing ledger or hard spend limit. Metadata writes are best-effort, and usage may undercount if persistence fails.
- The host's existing demo HTTP Basic authentication remains in place. Only the exact tenant chat POST and tenant usage GET bypass Basic authentication, because they enforce Bearer authentication themselves. Administration requires the independent admin key in addition to the hosted demo credentials. Never distribute either credential as a tenant key.
- Tenant quotas currently cover chat only, not authentication failures or usage-read requests. This version has no self-service signup, per-user RBAC, key expiry, global spend controls, streaming, OpenAI-compatible endpoints, or database row-level security. Tenant isolation is enforced in the application plus the foreign key constraint, not a separate database per tenant. Deploy as a protected portfolio/demo environment, not a public paid service.

## 1. Local installation on Windows

Start at the repository root, with a clean working tree.

```powershell
git switch main
git pull origin main
git switch -c v0.4-tenant-access
```

Extract the provided overlay and copy its **contents** (backend, frontend, docs, .github) into the existing project root. Replace the included tracked files. The overlay includes no real .env, dependency directories, or databases.

Generate a new administrator secret locally:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

In **backend/.env** (not frontend/.env, not the root .env), add:

```dotenv
NEXUS_ADMIN_KEY=your_new_random_secret
```

Use the actual generated value privately and leave the existing variables alone. An absent or short (under 32 characters) admin key disables all new tenant APIs; the original demo is unaffected. Do not commit any secret or paste credentials into chat.

Install the additional development dependency and verify:

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
cd ..
docker compose up --build -d
docker compose ps
docker compose logs --tail 80 web
```

The local Docker build applies the additive Alembic migration automatically. It does not delete or modify old request data. Do not run `docker compose down -v` or downgrade the database; downgrade removes the new tenant tables.

Open http://localhost:5174 and choose **API Keys**. Unlock with the newly configured admin key. Create a tenant named e.g. Portfolio Demo with 2 requests/minute. Issue a key named Local Client, copy it once, and dismiss the revealed secret. Each time you navigate away from the page its admin credential is discarded.

## 2. Test the real local request flow

Run the following in PowerShell with Docker running. The key is a *tenant API key*, not the admin secret or a provider API key. This example makes one real model request, then a cache hit and an expected 429 if caching is enabled and provider generation succeeds without fallback. Start with a fresh tenant/quota window.

```powershell
$secure = Read-Host "Paste newly issued tenant API key" -AsSecureString
$token = [System.Net.NetworkCredential]::new("", $secure).Password
$headers = @{ Authorization = "Bearer $token" }
$base = "http://localhost:5174/gateway/api/v1/tenant"
$body = @{
  prompt = "Explain Redis caching in one sentence."
  provider = "gemini"
  use_cache = $true
  max_tokens = 128
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri "$base/chat" -Headers $headers -ContentType "application/json" -Body $body
Invoke-RestMethod -Method Post -Uri "$base/chat" -Headers $headers -ContentType "application/json" -Body $body
try {
  Invoke-RestMethod -Method Post -Uri "$base/chat" -Headers $headers -ContentType "application/json" -Body $body
} catch {
  $_.Exception.Response.StatusCode
}
Invoke-RestMethod -Method Get -Uri "$base/usage?days=7" -Headers $headers
```

Refresh tenant usage in the console. Revoke the key and repeat the usage request; it should return 401. Remove local PowerShell variables when finished:

```powershell
Remove-Variable token,secure,headers
```

For direct FastAPI development (without the combined Docker web service), use http://127.0.0.1:9000/api/v1/tenant instead, with the local backend and migrations started manually. The combined Docker/Render app mounts FastAPI at /gateway.

## 3. API contract

All paths below are relative to the FastAPI mount (`/gateway` in the packaged service).

| Method | Endpoint | Auth |
|---|---|---|
| GET / POST | /api/v1/admin/tenants | Admin |
| POST | /api/v1/admin/tenants/{tenant_id}/settings | Admin |
| GET / POST | /api/v1/admin/tenants/{tenant_id}/keys | Admin |
| POST | /api/v1/admin/tenants/{tenant_id}/keys/{key_id}/revoke | Admin |
| GET | /api/v1/admin/tenants/{tenant_id}/usage?days=7 | Admin |
| POST | /api/v1/tenant/chat | Bearer |
| GET | /api/v1/tenant/usage?days=7 | Bearer |

Admin list endpoints support offset and limit (max 100). Usage days range 1–30. Chat prompt limit is 20,000 characters; existing max_tokens range remains 1–4096. The existing native chat schema is retained. Bearer credentials are used in Authorization, never as a query parameter. Admin credentials use X-Nexus-Admin-Key. When combined hosting Basic auth is enabled, admin requests must ALSO include valid Basic authorization. Responses: 401 bad/inactive credentials, 404 unknown tenant/key under the requested owner, 409 duplicates/conflicts, 422 invalid input, 429 tenant quota exhausted, 503 disabled feature or dependency failure.

## 4. Evidence and CI

The offline suite uses SQLite for real SQLAlchemy persistence, simulated Redis, and synthetic providers. The existing 90% coverage gate is expanded to include tenant API, access and usage modules; it still does not represent all application code. The new tenant-integration workflow uses GitHub Actions PostgreSQL 16 and Redis 7 service containers, applies the actual Alembic migration, checks for schema drift, builds/lints the React console, exercises the combined app's Basic/Bearer boundary and tests tenant cache/quota/usage against real services. Provider calls are simulated; no paid API keys are required in CI.

Only after local tests and both CI workflows pass, merge through a pull request. Set a DIFFERENT, newly generated NEXUS_ADMIN_KEY privately in Render's Environment page before deploying tenant functionality. Keep NEXUS_REQUIRE_AUTH and DEMO_PASSWORD configured for the hosted console. Never use the demo credentials as the admin key. The new database migration will apply on startup. Do not disable protections merely to make the demo easier to access.

## 5. Next milestone

OpenAI-compatible SDK endpoint and streaming, then production-grade access controls and observability. Do not market the current system as enterprise-ready or use the synthetic benchmark as a production capacity claim.

### Overlay verification

Verified against main commit `1decc7d7248b51622bc4e22ec62661256dad16eb` using retained backend sources and the frontend overlays plus the repository lockfile:

- Python 3.12: 146 automated tests passed; 93.10% coverage across the expanded scope (90% gate).
- PostgreSQL 16: migration from an empty database through both revisions passed, and Alembic detected no schema drift.
- Real local Redis + PostgreSQL: integration smoke test passed, including two concurrent requests sharing a one-request quota, cache and usage isolation, and hosted authentication.
- Frontend: TypeScript/Vite build and ESLint passed using the repository lockfile. Vite reports a non-blocking chunk-size warning (bundle >500 kB).
- Docker build and Render deploy are not executed in this verification workspace. Confirm the Windows/Docker installation and GitHub Actions before merging/deploying.
