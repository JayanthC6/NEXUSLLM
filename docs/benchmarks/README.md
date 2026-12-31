# NexusLLM performance and reliability evidence

**Experiment date:** 2026-12-31. Results below are transcribed from the
project owner's local benchmark summaries (Windows, Redis 7.4.7). The raw
per-request logs and machine specifications were not supplied with those
summaries. [Per-case reported results](user-reported-2026-12-31.csv) preserve
all 50 rows, not just the best runs.

## Result at a glance

| Scope | Cases passed | Recorded HTTP requests | HTTP 200 | Expected 429 | Unexpected failures |
|---|---:|---:|---:|---:|---:|
| Smoke test | 5/5 | 1,323 | 893 | 430 | 0 |
| Main experiment | 45/45 | 199,856 | 143,615 | 56,241 | 0 |
| Combined | 50/50 | 201,179 | 144,508 | 56,671 | 0 |

The main experiment exercised 10, 30 and 50 concurrent Locust users,
five scenarios and three repeated runs per scenario. Each test had a 15-second
configured time limit, with an artificial 80 ms delay per upstream provider
attempt. The separate smoke test used 5 users and 5 seconds per case.

## Main experiment: mean throughput (requests/s)

| Scenario | 10 users | 30 users | 50 users |
|---|---:|---:|---:|
| Direct-provider baseline | 85.50 | 245.46 | 377.45 |
| Uncached gateway | 85.40 | 238.38 | 377.50 |
| Prewarmed cache | 348.84 | 533.62 | 573.59 |
| Synthetic failover | 84.71 | 233.49 | 374.37 |
| Rate limiting | 347.92 | 488.66 | 569.79 |

Each value is the arithmetic mean of the three reported run-level
throughput values, not the maximum or a pooled throughput. Rate-limit
throughput includes accepted and rejected HTTP requests.

## Main experiment: mean of per-run latency percentiles (ms)

| Scenario | Users | p50 | p95 | p99 |
|---|---:|---:|---:|---:|
| Uncached | 10 | 96.00 | 120.00 | 163.33 |
| Uncached | 30 | 99.00 | 133.33 | 196.67 |
| Uncached | 50 | 99.67 | 143.33 | 303.33 |
| Cache-hit | 10 | 11.33 | 28.33 | 57.67 |
| Cache-hit | 30 | 27.00 | 48.33 | 130.00 |
| Cache-hit | 50 | 43.00 | 95.67 | 160.00 |

These are means of the reported per-run percentiles; they are not pooled
percentiles for all requests. Paired cache median latency reductions averaged
88.20%, 72.75% and 56.85% at 10, 30 and 50 users respectively. The highest
single-run paired reduction was 92.63% (10 users, repeat 2). The 10-user
cached throughput varied from 220.60 to 444.81 req/s, so variability matters.

## Findings

- **Gateway overhead:** differences of mean per-run p50 between uncached
  and baseline were 0.00, 2.33 and 0.67 ms. These small rounded differences
  cannot establish zero actual overhead.
- **Caching:** the main test returned 57,738 verified prewarmed cache hits.
  Cached throughput grew only about 7.5% from 30 to 50 users while mean
  run-level p95 rose from 48.33 to 95.67 ms. This warrants investigation,
  not a claim that Redis itself is the bottleneck.
- **Failover:** 28,367 successful responses during sustained simulated
  primary outage. Recovery timing and all-providers-down behavior are not
  measured by this experiment.
- **Rate limiting:** 56,241 expected 429s and 90 successful requests across
  9 short main runs. All 9 checks passed. These are not failed generations.
- **Correctness:** all 45 main scenario checks passed, with zero recorded
  unexpected HTTP or routing-validation failures.

## Reproduce

See the [benchmark setup](../../backend/benchmarks/README.md).

From the repository root, with Docker Desktop running:

```powershell
docker compose -p nexusllm-bench -f backend/benchmarks/compose.yml up -d --wait
cd backend
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-benchmark.txt
python -m benchmarks.run --users 10 30 50 --duration 15 --repeats 3
```

For diagnostic profiling use the updated harness:

```powershell
python -m benchmarks.run --users 10 30 50 --duration 20 --repeats 2 --scenarios uncached cache-hit --profile
```

Inspect the printed results directory's `profile_summary.md`,
`summary.csv`, and per-case `app_profile.json` and `resource_profile.json`.
Compare profile-enabled runs with each other and compare unprofiled runs
separately. CPU usage near one core, rising timer lag, or increases in Redis
command latency are diagnostic signals; none independently identifies a cause.
Record machine CPU, RAM, OS, background workload and software versions when
sharing new results. Do not commit environment credentials or raw sensitive logs.

## Scope and limits

This is a local, single-process, single-load-generator, closed-loop synthetic
experiment. Real Redis is used but provider calls are simulated, the cache
is intentionally prewarmed, and PostgreSQL request persistence, the deployed
authentication middleware, real external network and frontend are excluded.
Ramp and drain are included. No claim is made about actual LLM token
throughput, production load capacity, real provider latency, cost reduction,
or production hit rates. Profiling results are intentionally left unreported
until measured on the project owner's machine.

Related reliability evidence: the owner reported 137 passing automated
backend tests, 95.16% line coverage **of selected gateway modules**, and
passing CI on Python 3.12 and 3.13. Those are a separate verification result,
not part of this load-test count.
