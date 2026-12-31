# NexusLLM diagnostic profile

Profiling adds overhead; compare only like-for-like runs and use unprofiled runs for headline throughput.
Mean gateway and Locust CPU use in-process cumulative CPU clock deltas relative to wall time, rather than sampled psutil CPU percentages.
Process CPU is percent of one logical core (100% = one fully occupied core; may exceed 100%).
Gateway CPU window starts after cache warmup and ends at the snapshot; Locust CPU covers test_start to test_stop. Sampled CPU and RSS remain in per-case resource profiles.
Host CPU is percent of total logical CPU capacity. Redis CPU uses INFO CPU counter deltas.
ASGI time includes request handling, serialization and send waits; Redis command time includes pool, network and scheduling.
Event-loop delay is timer overshoot; it is not an exact measurement of blocking time.
Sampled CPU and loop sampling include load-generator launch/ramp/drain. Values are diagnostic, not causal proof.
Client vs server p95 cannot be subtracted to isolate network cost. Missing values are N/A.

| Scenario | Users | Repeat | Client | Req/s | Client p95 ms | ASGI p95 ms | Redis command p95 ms | Loop lag p95 ms | Gateway mean CPU % | Locust mean CPU % | Redis mean CPU % | Host mean CPU % |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cache-hit | 30 | 1 | requests | 495.27 | 53.0 | 12.344 | 11.375 | 13.0 | 60.9 | 96.16 | 7.43 | 44.09 |
| cache-hit | 30 | 1 | fast | 705.42 | 57.0 | 23.518 | 22.414 | 13.0 | 77.91 | 79.82 | 10.51 | 45.35 |
| cache-hit | 30 | 2 | fast | 670.63 | 62.0 | 26.906 | 25.738 | 28.0 | 77.05 | 74.72 | 10.41 | 49.02 |
| cache-hit | 30 | 2 | requests | 570.25 | 49.0 | 13.493 | 12.512 | 13.0 | 69.27 | 94.59 | 9.25 | 44.74 |
| cache-hit | 50 | 1 | requests | 561.76 | 98.0 | 22.364 | 21.543 | 13.0 | 70.06 | 95.17 | 9.14 | 38.91 |
| cache-hit | 50 | 1 | fast | 703.66 | 110.0 | 44.004 | 42.65 | 44.0 | 80.09 | 76.38 | 10.92 | 44.49 |
| cache-hit | 50 | 2 | fast | 689.54 | 120.0 | 48.156 | 46.338 | 44.0 | 78.12 | 75.07 | 11.03 | 45.2 |
| cache-hit | 50 | 2 | requests | 592.88 | 81.0 | 22.752 | 21.92 | 13.0 | 71.28 | 94.4 | 9.62 | 40.88 |

## Paired load-generator comparison

Different HTTP clients exercise the same workload but have different implementation costs. Changes are not production speedups.

| Scenario | Users | Repeat | Requests client req/s | Fast client req/s | Difference % |
|---|---:|---:|---:|---:|---:|
| cache-hit | 30 | 1 | 495.27 | 705.42 | +42.43% |
| cache-hit | 30 | 2 | 570.25 | 670.63 | +17.60% |
| cache-hit | 50 | 1 | 561.76 | 703.66 | +25.26% |
| cache-hit | 50 | 2 | 592.88 | 689.54 | +16.30% |

Per-case resource_profile.json contains CPU/RSS samples; app_profile.json contains counts and timing percentiles. Summary CSV also includes peak CPU and RSS.
