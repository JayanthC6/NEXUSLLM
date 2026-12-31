# NexusLLM automated reliability tests

## Run locally

From the project root in PowerShell:

    cd backend
    .\venv\Scripts\Activate.ps1
    python -m pip install -r requirements-dev.txt
    python -m pytest -q
    python -m pytest --cov --cov-report=term-missing --cov-fail-under=90

The production runtime and frontend do not need to be started. The test suite
uses dummy credentials and prevents external HTTP, Redis, and PostgreSQL
access. Existing manual scripts remain separate.

## Reliability regression: malformed responses

Previously, empty or malformed upstream data raised a generic ValueError and
stopped routing before fallback. Both provider adapters now translate decoding,
structural, and response-validation failures into InvalidProviderResponseError.
The gateway counts these as provider failures and tries the next provider
without retrying the malformed response on the primary provider.

Explicit upstream content rejections are not treated as provider outages and
do not trigger fallback. Ordinary ValueError exceptions are still not eligible
for fallback. Nonempty token-limited text remains a successful response.
When both upstream providers produce invalid responses, the gateway returns
the existing 503 all-providers-failed response with attempted-provider history.

The baseline expected failure is now a passing regression test. The provider
transport, gateway, API, and retry-policy tests cover both routing directions.

## Test architecture and scope

- Pytest/pytest-asyncio run unit tests of routing, retries, circuit breakers,
  caching, rate limiting, metrics, pricing, and logging.
- HTTPX MockTransport exercises actual provider adapters with simulated
  HTTP answers; ASGITransport exercises the real chat router in-process.
- Dependency mocks and isolated state prevent external charges and mutations.
- The coverage source list is defined in .coveragerc. The reported measure
  is line coverage of those selected gateway modules, not the entire backend.
- Actual Redis Lua execution, PostgreSQL behavior, full web middleware,
  deployment, and performance still require separate integration testing.

## Verified results

| Stage | Test outcomes | Scoped line coverage |
| --- | --- | --- |
| Initial suite, Windows/Python 3.12.7 | 105 passed, 1 expected failure | 96% |
| Provider fix, Linux/Python 3.12.16 | 137 passed, 0 expected failures | 95.16% (551/579 statements) |

The percentage decreased slightly because more response-validation branches
were added. The tests were run using the pinned production dependencies.
The updated suite still needs an independent run on Windows and CI.

## Continuous integration

The workflow .github/workflows/backend-reliability.yml runs the offline suite
on GitHub-hosted Linux runners with Python 3.12 and 3.13 for pushes to main,
pull requests targeting main, and manual runs. It uses read-only contents
permissions and a 90% scoped line-coverage floor. The workflow needs no API
keys or cloud credentials. It does not deploy the application or configure
branch protection. GitHub Actions results are pending the first push/PR.

Next steps: check CI, then add isolated real-service integration tests and
performance benchmarks.
