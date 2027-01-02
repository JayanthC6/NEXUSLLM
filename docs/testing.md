# Testing and verification

## Verification scope

The developer performed manual local Docker checks for real Gemini/Groq generation, cache miss/hit, fallback after a provider error, native SSE and cancellations recorded as logical 499, OpenAI SDK streaming for both routing aliases, request logs, theme and code-copy behavior. Prometheus scraped the running gateway, Grafana rendered actual request/latency metrics, and Tempo retrieved trace IDs shown in the developer console. These are practical development smoke tests, not a production load or availability benchmark.

## Automated regression suite

In the backend virtual environment:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
```

Release package result: **238 tests passed, 95.38% scoped line coverage**, exceeding the 90% threshold. Tests isolate external HTTP, PostgreSQL and Redis I/O using fakes, covering retry/deadline handling, circuit state, caching, request logging, cost calculations, rate limits, routing metrics, tenant authorization and usage, the compatibility API and SDK, streaming, trace metrics and public-demo admission. Coverage is for the components listed in backend/.coveragerc, not all backend files.

The existing CI integration smoke script uses an isolated migrated PostgreSQL database and real Redis with simulated providers. v1.0 extends it to check a public streaming request, per-client refusal and global quota across concurrent distinct clients. It must pass in CI; it was not executed against real services in the package workspace.

## Frontend validation

From frontend/:

```powershell
npm ci
npm test
npm run lint
npm run build
```

Release package result: **16 tests passed**; lint and build passed using the existing locked dependency install. Tests cover stream parsing and partial-output behavior, response correlation, developer examples, finish reasons and safe Markdown code rendering. Actual browser verification and a fresh install remain local/CI checks.

## Hosted and local acceptance

Use [DOCKER-SETUP.md](../DOCKER-SETUP.md), [RELEASE.md](RELEASE.md) and [DEPLOYMENT.md](DEPLOYMENT.md) to validate the actual compiled image and the public/authenticated access boundaries. Verify the shared quota with an excessive-token request (422) and the CI integration script; avoid deliberately exhausting provider credits.

Keep external telemetry private. Do not interpret liveness as provider health, HTTP 200 as a guaranteed complete stream, a cache hit as zero infrastructure cost, or sample telemetry as a production performance claim. Cancellation is recorded as logical 499 when detected; it is not an HTTP response to a disconnected user. Cost figures are estimates and can omit failed/partial/retried provider work.
