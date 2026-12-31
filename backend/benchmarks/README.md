# NexusLLM performance benchmark suite

This suite measures the current gateway under reproducible, synthetic HTTP
workloads using Locust, real local Redis, and two deterministic simulated LLM
providers. It intentionally excludes PostgreSQL request logging, the production
application middleware, real provider APIs, cloud networking, and frontend
rendering. **It is not a production load test or a real-provider comparison.**

## Setup (Windows PowerShell)

From the project root with Docker Desktop running:

```powershell
docker compose -p nexusllm-bench -f backend/benchmarks/compose.yml up -d --wait
cd backend
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-benchmark.txt
```

Skip activation if your backend virtual environment is already active. This
starts a **separate**, password-protected test Redis service on loopback port
16389. The password is a fixed non-secret test credential. No volume is
mounted, no production Redis or database is used, and no real provider key is
needed. Do not point the runner at another Redis instance or expose the
benchmark server publicly. Stop other benchmark runs before starting another.
There is no need to stop the existing local NexusLLM application or run
Uvicorn manually; the runner launches and stops its own server per scenario.

### Smoke test

```powershell
python -m benchmarks.run --users 5 --duration 5
```

### Main experiment

```powershell
python -m benchmarks.run --users 10 30 --duration 15 --repeats 3
```

Expect roughly the duration multiplied by the number of cases plus startup
time. With two concurrency levels, five scenarios, and three repeats there are
30 cases. Use the short smoke test first.

Choose individual scenarios or a different simulated latency:

```powershell
python -m benchmarks.run --users 10 --duration 15 --scenarios baseline uncached cache-hit --delay-ms 80
```

The runner accepts 1–100 users, 3–120 seconds per case, 1–2000 ms synthetic
provider delay, and 1–5 repeats. Very short cases, low concurrency or slow
simulated responses may not produce sufficient rate-limit/circuit events; a
failed check is retained instead of being called a successful demonstration.

### Shutdown

From the project root:

```powershell
docker compose -p nexusllm-bench -f backend/benchmarks/compose.yml down
```

This removes only the disposable benchmark Redis service.

## Experimental design

| Scenario | Behavior | Expected evidence |
|---|---|---|
| baseline | Direct simulated Gemini, same FastAPI HTTP endpoint and schemas | Reference client latency |
| uncached | Real chat route, gateway/routing/breaker/metrics; no cache lookups | Successful primary calls; comparison with baseline |
| cache-hit | Real Redis cache prewarmed with one identical request before timing | All requests served by cache; zero upstream attempts |
| failover | Synthetic Gemini connection failure, healthy simulated Groq | Valid fallback responses; primary attempts and circuit skips |
| rate-limit | Real Redis Lua fixed window: 10 requests per 60 seconds per IP | Valid 200s followed by expected 429s and Retry-After |

All five cases run in independent one-worker Uvicorn processes. The two simulated
providers use the same artificial delay (80 ms default); the failure scenario
uses that delay before throwing an HTTP connection error. The primary circuit
opens after three recorded failures; recovery is disabled for the measured
interval by using a 3600-second cooldown. Concurrent in-flight requests can
still record additional attempts. Rate limiting is disabled in the other four
cases so it does not cap their throughput. The load generator is on loopback
and uses a 10 ms wait between responses, concurrent closed-loop users rather
than a fixed request arrival rate. Locust ramps at the requested user count
per second. Ramping and request drain are included. Each case gets unique
synthetic content, a fresh application state and an independent gateway. The
rate-limit case deletes only the loopback IP's counter in the isolated Redis.
The cache key expires automatically. This suite never flushes Redis.

## Reports and interpretation

Open the printed `benchmarks/results/<run-id>/summary.md` in VS Code; the
same directory has summary CSV/JSON, environment metadata and per-case folders.
Each case includes Locust's HTML report and periodic CSV exports, final
observations (including final in-memory Locust counts, throughput and
percentiles), server metrics, correctness checks, and logs. The final
observations are authoritative for totals; Locust's periodic CSV snapshots
may end before the final in-flight requests complete.

- **Throughput:** Locust's total requests/second, not model completions/second.
- **p50 / p95 / p99:** approximate client-observed latency percentiles in ms.
  p95 means about 95% of responses completed at or below the reported latency.
- **Expected 429:** valid throttled responses count toward throughput, but not
  successful generations; unexpected failures remain failures.
- **Gateway overhead:** difference between uncached and baseline median
  latency for the same concurrency/repeat. Small differences may be noise.
- **Cache latency reduction:** compares warm cache and uncached medians using
  the fixed artificial upstream delay. It does not predict production savings
  or production cache-hit percentage.
- **Failover:** checks successful routing to backup and that circuit-open
  requests skip the unhealthy primary. It does not measure recovery time.
- **Rate limiting:** validates the fixed window for one client IP and counts
  allowed and blocked requests. Short cases require exactly 10 accepted
  requests; longer runs may cross another window. Mixed 200/429 percentiles
  are not generation-only latency.
- **Correctness:** the runner fails if scenarios have unexpected HTTP errors,
  routing/content mismatches, counters that do not agree, or missing expected
  behavior. Do not report failed cases as evidence of successful performance.

Generated reports are ignored by Git. Keep a reviewed, sanitized report or a
summary in project documentation if desired, including the machine,
configuration, all repeated runs, and limitations. Results vary by hardware,
OS, competing processes, and provider simulation. The full production stack
and external provider latency require separate integration and load studies.
Access logs and repetitive benchmark gateway/rate-limit warnings are suppressed
so terminal logging does not dominate the workload. This is benchmark-only;
production files and settings are unchanged.

## Diagnostic profiling

The optional `--profile` switch records ASGI request handling latency,
Redis command round-trip latency (including connection-pool waiting,
networking and scheduling), event-loop timer overshoot, gateway/Locust
process CPU and RSS, total host CPU, and Redis CPU counter deltas.
No production code is changed. Profiling is disabled by default and adds
measurement overhead when enabled.

First verify the diagnostic setup with:

```powershell
python -m benchmarks.run --users 5 --duration 5 --scenarios uncached cache-hit --profile
```

Then perform the controlled diagnostic comparison:

```powershell
python -m benchmarks.run --users 10 30 50 --duration 20 --repeats 2 --scenarios uncached cache-hit --profile
```

This produces 12 cases and normally takes around 5 minutes including setup.
Check the printed `profile_summary.md`; individual cases also have
`app_profile.json` (request/Redis/event-loop timings) and
`resource_profile.json` (CPU/RSS time series). Summary CSV contains peak
CPU and RSS as well.

- Gateway and Locust CPU percentages are relative to one logical core;
  100% represents one fully occupied logical core. Host percentages are
  relative to the entire machine.
- Redis CPU is calculated from its process user/system CPU counter deltas
  across the sampled window; it includes any other clients using that
  dedicated instance.
- Per-process samples occur approximately every 0.5 seconds; event-loop
  probing uses 50 ms sleeps. The diagnostic windows include startup of
  Locust, ramp and drain, not steady-state-only traffic.
- Each timer retains up to the most recent 100,000 observations while
  counting all observations. The report gives nearest-rank p50/p95/p99
  of the retained samples. Missing data is N/A, not zero.
- Redis timings do not isolate Redis server execution time; high Redis
  timing can reflect client scheduling, TCP round trips or pool waits.
  ASGI timing includes response serialization and send awaits.
- Client p95 minus ASGI p95 is not a valid network-latency percentile.
- Collect multiple repeats and use profiling to select a specific hypothesis;
  do not compare instrumented throughput against uninstrumented throughput
  as if the harnesses had identical overhead.

### Diagnose load-generator sensitivity

If sampled process CPU readings are suspicious or throughput stops scaling,
use the optional `--clients` argument to compare the default Requests-based
HttpUser against Locust's FastHttpUser (backed by geventhttpclient).

```powershell
python -m benchmarks.run --users 30 50 --duration 20 --repeats 2 --scenarios cache-hit --profile --clients requests fast
```

Eight cases run with the same synthetic workload, validation checks, one
outstanding request per user, 10 ms wait time, timeout settings and real
dedicated Redis. Client order reverses on even repeats to reduce order bias.
The default still uses the original Requests client.
The profile report includes a paired client comparison for passing cases
only, and summary rows identify which client was used. Redis and API behavior
do not change between the client variants.

The mean gateway and Locust CPU figures now come from each process's own
cumulative process-time clock divided by its measured wall interval.
The gateway counter starts after cache prewarming; Locust starts counting on
test_start and stops on test_stop. The two CPU windows are different and
include setup/ramp/drain appropriate to each process. Sampled psutil CPU is
still preserved in the resource profile and summary CSV for cross-checking.
Peak CPU is still sampled, and RSS is sampled. If the direct CPU readings
also look implausible, treat them as uncertain rather than assuming a
process is idle.

A faster load generator may expose additional capacity, but this is not
an optimization of NexusLLM itself. Client choice changes how the load is
generated and can shift bottlenecks. Equal or lower throughput does not
establish that Redis is the bottleneck. Keep profiling results separate
from unprofiled historical measurements.

The client comparison runner adds a two-second quiet drain after the
configured load interval for both client variants. No new requests are
started after that interval; in-flight requests must complete if possible.
Strict server/client count checks still apply. Locust's request-rate
denominator ends at the last recorded response. This small measurement
protocol change means old and new reports are not strictly comparable;
compare paired runs within the new report.
