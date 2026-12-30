# Testing and verification

## Locally demonstrated checks

| Check | Evidence / result |
| --- | --- |
| Gemini provider generation | Real normalized response returned with provider/model, latency and tokens |
| Groq provider generation | Real normalized response returned with provider/model, latency and tokens |
| Fallback and circuit recovery | Manually exercised during development using a simulated provider failure and recovery test |
| Redis connectivity | Connected; stored value read back; TTL 60 seconds observed |
| Redis response caching | Cache miss followed by successful cached response retrieval in the manual test |
| PostgreSQL connection | Successful connection to the NexusLLM database on PostgreSQL 16 |
| PostgreSQL request persistence | SQL queries returned normal, failed and cached request records |
| Analytics | Overview, provider aggregates, paginated history, time series and cost responses verified against local API outputs |
| Settings | Actual local response verified; expected models and circuit thresholds displayed in frontend |
| Frontend | Seven pages rendered against the live backend; light/dark themes and API documentation link exercised |
| TypeScript and Vite | Production build completed successfully |
| ESLint | Clean run after moving utility exports out of a React component module |

These checks are manual integration and build validation, not an exhaustive automated test suite or a formal benchmark.

## Reproduce local checks

Activate the backend virtual environment, ensure Docker services are healthy and use the configured local database.

```powershell
cd backend
.\venv\Scripts\Activate.ps1

python -m tests.test_redis_manual
python -m tests.test_cache_manual
python -m tests.test_database_manual
```

Expected: Redis read/write and TTL output, cache test pass and PostgreSQL connection success.

Additional existing manual scripts include `tests.test_gemini_manual`, `tests.test_groq_manual` and `tests.test_circuit_breaker_manual`. The provider scripts make real upstream requests and require valid credentials. Inspect a manual test before executing it if you need to avoid external calls or state changes. Do not intentionally overload external providers to demonstrate failures.

Run frontend validation from `frontend/`:

```powershell
npm run lint
npm run build
```

Check API liveness and the allowlisted settings endpoint:

```powershell
Invoke-RestMethod "http://127.0.0.1:9000/health"
Invoke-RestMethod "http://127.0.0.1:9000/api/v1/settings" | ConvertTo-Json -Depth 10
```

The settings response should expose application identity, models, cache/rate-limiting configuration, retry, circuit and timeout values; it must not expose secret API keys, database passwords, Redis URLs or database URLs.

## Frontend integration checklist

- Open every page and confirm its tables/graphics are populated from live API data.
- Submit a short prompt using automatic routing.
- Select an explicit provider and enable caching; repeat identical inputs within TTL to verify a cache hit when the first request is cacheable.
- In Request Logs, use provider/status filters, select different rows and change page size to test server-side pagination.
- In Live Monitoring, switch between hourly and daily aggregation.
- In Cost & Usage, check that unknown cost records and null cost amounts remain distinct from zero estimates.
- Verify light/dark/system theme changes and persistence on reload.
- Open API Documentation in a separate tab using the configured backend address.
- With FastAPI stopped temporarily, verify error states and restart before retrying.

The checklist includes recommended regression checks; it does not assert every individual combination has been exhaustively executed.

## Observed development snapshot

One recorded local seven-day response contained 17 requests, 10 cached requests, 1,872 recorded tokens, and USD 0.0003747 in estimated costs. Only 3 of 17 requests had recorded estimates (17.65% coverage). This is a small development data set, not a cost-savings measurement or production benchmark.

## Next testing improvements

- Add deterministic tests for retries, timeout budgeting and fallback using mock provider adapters.
- Cover CLOSED → OPEN → HALF_OPEN transitions and concurrent probe admission.
- Test Redis outages, cache key isolation, rate-limit boundaries and database failures.
- Exercise request-history filters and pagination against a test PostgreSQL database.
- Add a CI workflow and a controlled load test for concurrency, latency distributions and error rates.
