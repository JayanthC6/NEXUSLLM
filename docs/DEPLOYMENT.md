# NexusLLM v1.0 — deployment and public demo

The release supports the existing combined Dockerfile. It does not require a new database schema or another hosted service beyond PostgreSQL and Redis. Public exposure is disabled by default.

## 1. Choose access mode

| Surface | Private hosted mode | Public demo mode |
| --- | --- | --- |
| Console, read-only analytics and Swagger | Basic credentials | Anonymous, shared demo data |
| Native chat and native SSE | Basic credentials + existing rate limiter | Shared public caps + existing rate limiter |
| API Keys page | Basic credentials, then admin key | Visible lock screen; operations require administrator key |
| Tenant / OpenAI-compatible API | Tenant bearer key | Tenant bearer key |
| Other paths | Basic credentials | Basic credentials |
| /healthz | Public liveness only | Public liveness only |

The hosted Basic username/password are **not** tenant credentials. The admin key is separate and never belongs in the public frontend or a LinkedIn post. Public users cannot create their own tenant keys. If you want someone to test SDK integrations, issue a dedicated temporary tenant key privately with a low quota and revoke it afterward. Never post a key in a public README.

## 2. Prepare isolated demo resources

Use a separate demo-only PostgreSQL database, dedicated Redis database/instance and provider project/credentials before enabling anonymous access. Do not use a production or private dataset, a shared private cache, or provider credentials with an unrestricted budget. If an earlier hosted instance already contains only demo data, confirm this before reusing it. Otherwise keep it private and create a separate demo service/resources. Do not delete existing data to prepare a demo.

Request Logs contains request metadata (IDs, timing, model, status, tokens and costs), not prompt/response bodies or tenant identity. Public users can see this shared console history. Redis can retain response content until TTL expiry; cache hits depend on the prompt and request parameters. Tenant usage has separate protected routes, but aggregate process metrics may include broader activity. The public instance should serve only demonstration traffic and should never receive sensitive prompts. Prompts can be processed and retained by provider services according to their policies.

Configure upstream provider usage restrictions, budgets/alerts and supported models before making the app public. A gateway request can have multiple provider attempts. The demo caps don't guarantee a zero bill or cover authenticated tenant traffic. Use persistent non-evicting Redis for quota counters; eviction, deletion or a service reset can reset the window. Ensure Redis supports EVAL (the atomic quota operation) and validate connectivity using the actual host.

## 3. Configure the hosted Docker service

Use your existing Render Docker Web Service connected to the GitHub repository and the merged main branch, or a separate dedicated demo service. Choose the root Dockerfile, and leave its startup command in place (Alembic migration then Uvicorn on the provided PORT). Set the health check path to `/healthz`. The health check confirms server liveness, not provider/database health.

In the hosting service's environment settings, set the values below on the server only. Existing database/Redis connection values must match the isolated demo resources. Do not paste secrets into chat, GitHub, frontend Vite variables, or console screenshots.

| Variable | Value / example |
| --- | --- |
| APP_VERSION | 1.0.0 (or remove an old explicit override) |
| GEMINI_API_KEY, GROQ_API_KEY | Your separate demo credentials |
| GEMINI_MODEL, GROQ_MODEL | Existing, working provider model IDs |
| DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD | Demo PostgreSQL connection fields (e.g. Neon; respect provider TLS settings) |
| REDIS_URL | Isolated demo Redis URL (e.g. Upstash rediss:// URL with the correct TLS connection) |
| NEXUS_ADMIN_KEY | Independently generated private random secret, at least 32 characters |
| DEMO_USERNAME | demo (or your chosen private Basic username) |
| DEMO_PASSWORD | Independently generated private password, at least 16 characters; required even in public mode |
| NEXUS_REQUIRE_AUTH | true |
| NEXUS_PUBLIC_DEMO | false initially; true only after verifying isolated data and provider limits |
| DEMO_DAILY_REQUESTS | 30 |
| DEMO_MINUTE_REQUESTS | 6 |
| DEMO_CLIENT_MINUTE_REQUESTS | 3 |
| DEMO_MAX_PROMPT_CHARS | 2000 |
| DEMO_MAX_TOKENS | 1024 |
| NEXUS_OBSERVABILITY | false (local instrumentation overlay stays private) |

Use the actual credential values from providers/host; don't enter literal placeholders. Generate a new random secret locally for each admin/Basic credential:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Rotate any previously exposed credentials and revoke obsolete tenant keys. Deploy with HTTPS. Do not publish ports for PostgreSQL, Redis, Prometheus, Tempo, or Grafana. The new settings apply on process restart. Build/deploy first in private mode, check the deployment logs (without sharing secrets), then enable public mode and redeploy/restart. Hosting UI labels and service behavior may vary; no hosting services are modified by the patch itself.

## 4. Limits and semantics

Both native console POST routes share a single Redis admission budget, independent of the old rate limiter. Defaults: 30 per 24-hour fixed window anchored at the first admitted request, 6 per 60-second shared window, and 3 per 60-second client window (based on the server's effective client address). Proxy configuration can cause visitors to share a client bucket. A single global limit still applies across distinct client addresses.

A valid admission consumes one slot even if a later provider call fails, a cached response is returned, or the visitor cancels. Invalid, oversized or over-cap requests do not get a slot. Over-cap returns 429 with Retry-After; unavailable quota storage returns 503 and no upstream call. The 32 KiB chat body limit is enforced before JSON parsing. Prompt and requested output-token limits are validated server-side. Old rate limiting can impose an additional restriction. Rejected public admission requests do not create the normal PostgreSQL execution record; enabled middleware can still observe their status. These protections apply to native chat / native SSE, not the independently authenticated tenant API.

The shared quota is per Redis namespace, not a monetary cap, per-account guarantee or distributed abuse protection. The public read-only surfaces are not subject to the generation quota. Disable public mode if repeated abuse or unexpected usage occurs.

## 5. Live acceptance checklist

Open the actual Render HTTPS URL in an incognito window **without** Basic credentials.

- [ ] Overview and all read-only UI routes load with the public-demo notice; demo version is 1.0.0.
- [ ] API documentation opens; test a short buffered prompt or SSE from Playground, using the demo's quota responsibly.
- [ ] Test a repeated fixed-provider buffered prompt with identical settings, within cache TTL; check cache-hit metadata if the first response is cacheable. Allow at least a minute if the client quota is reached.
- [ ] In Swagger, inspect native endpoints; a request with over-limit max_tokens receives 422 without calling a provider. Use a small valid request only if needed; it shares the same quota.
- [ ] API Keys remains locked; no tenant listing or key creation without the administrator key. Tenant/OpenAI-compatible endpoints reject missing bearer credentials.
- [ ] Check Request Logs contains only demo metadata, and review provider console usage.
- [ ] Verify hosted CI checks pass. The raw standalone app is not the supported public deployment.
- [ ] Share only the actual HTTPS URL and GitHub repo after validation. Neither localhost nor an admin key belongs in the public link.

To stop anonymous generation and restore private access, set `NEXUS_PUBLIC_DEMO=false` and redeploy/restart; keep Basic auth enabled. Revoke tenant keys or disable tenant access separately if needed. This is a portfolio demo, not a guarantee of unlimited availability. When the demo exhausts its quota, users may still explore read-only pages.

