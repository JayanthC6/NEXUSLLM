# Architecture and reliability design

This document describes the implemented NexusLLM local MVP, with particular attention to the supplied gateway service and runtime configuration.

## Components and boundaries

| Component | Responsibility |
| --- | --- |
| FastAPI chat API | Validate/accept chat requests and coordinate response generation, cache/rate-limit behaviour and request metadata |
| GatewayService | Build the ordered provider candidate list and execute deadline-aware attempts |
| BaseProvider / adapter implementations | Integrate the upstream model APIs behind a normalized asynchronous interface |
| Routing service | Select the initial provider when automatic routing is requested and no recovery provider is prioritized |
| Retry service | Classify retry/fallback eligibility and calculate retry delay |
| Circuit breaker service | Track provider state, grant or deny attempts and manage half-open recovery probes |
| Metrics service | Track live provider success/failure and latency during the active gateway process |
| Redis | Cache entries with expiry and request rate-limit counters |
| PostgreSQL | Persist gateway request outcomes and request metadata for analytics |
| React console | Consume normalized API data; present routing, circuit states, live metrics, historical logs and effective settings |

## Request lifecycle

```mermaid
flowchart TD
    A["POST /api/v1/chat"] --> B["Gateway request validation and rate-limit/cache handling"]
    B --> C{"Cached response available?"}
    C -- Yes --> Z["Return cached response and recorded metadata"]
    C -- "No / bypass" --> D["GatewayService.generate"]
    D --> E["Choose ordered candidates"]
    E --> F{"Deadline remaining?"}
    F -- No --> T["Timeout"]
    F -- Yes --> G{"Circuit grants attempt?"}
    G -- No --> H["Record provider as skipped"]
    H --> N{"Another candidate?"}
    G -- Yes --> I["Budget attempt timeout; reserve time for backup"]
    I --> J["Await provider.generate"]
    J --> K{"Successful response?"}
    K -- Yes --> L["Update breaker / live metrics and response metadata"]
    L --> O["Return response"]
    K -- No --> M{"Eligible failure?"}
    M -- No --> P["Propagate error"]
    M -- Yes --> Q["Record breaker failure"]
    Q --> R{"Retry allowed and time remains?"}
    R -- Yes --> S["Wait calculated delay"]
    S --> F
    R -- No --> N
    N -- Yes --> F
    N -- No --> U["All providers failed or deadline exceeded"]
```

The diagram summarizes logical control flow. Rate-limit, cache and persistence handling belong to the API/service boundary; the gateway's generation loop is the central resilience mechanism. Not all chat outcomes reach an upstream model.

### Provider ordering

The gateway registers Gemini and Groq adapters. For an explicitly selected provider, that provider is first and the other registered provider is next.

For automatic routing:

1. Check for providers whose circuit reports recovery readiness.
2. If any are eligible for recovery testing, prioritize the first such provider in registry order.
3. Otherwise call the routing service to select the initial provider.
4. Append the remaining registered provider as fallback.

The gateway code delegates scoring/selection to a separate routing service. This document does not assert a particular cost/latency scoring formula because that service's implementation was not supplied for this documentation pass.

### Deadline and fallback

A gateway-generation deadline is calculated using `time.monotonic()` plus `GATEWAY_TIMEOUT`. Every provider attempt checks the remaining time before proceeding.

The attempt timeout is the minimum of the configured provider-attempt timeout and the remaining deadline. For a provider that is not last in the candidate list, it is additionally capped by half of the remaining time. The goal is to avoid exhausting the entire budget before the fallback provider gets a chance.

`asyncio.wait_for` bounds the provider coroutine. The loop catches timeout and HTTPX HTTP errors. It delegates eligibility classification to the retry service; noneligible errors propagate instead of being treated as generic provider outages.

Only eligible and retryable errors can be retried; the provider must still be in the closed circuit state, the attempt must not be a half-open recovery probe, and the retry count/deadline must permit it. A backoff delay is calculated by the retry service. The code checks that delay fits the remaining deadline before sleeping.

Defaults: one retry per provider, 0.5-second base delay, 8-second per-attempt timeout, 20-second gateway-generation deadline. The HTTP request timeout setting is separately configured to 30 seconds by default.

These budgets are not proof of a total HTTP response SLA. Rate limiting, Redis, database logging and other work outside this loop can contribute additional latency.

### Circuit breaker

The gateway uses circuit states CLOSED, OPEN and HALF_OPEN. A circuit may reject a request; the rejected provider is recorded as skipped. Recovery candidates can receive a half-open probe. The attempt's generation token is passed to the breaker when recording success/failure and when releasing a probe in a `finally` block.

- A successful provider response calls `record_success`.
- A caught timeout/HTTP error increments the live failure metric.
- An eligible failure calls `record_failure`.
- A half-open recovery probe is not retried by the gateway loop.
- A probe reservation is released in the finally block.

Default failure threshold is three and recovery cooldown is 30 seconds. The threshold and cooldown are now served by the read-only Runtime Settings API.

### Response metadata

On a successful non-cache provider response, the gateway populates:

- `fallback_used`: whether the responding provider differs from the first ordered candidate.
- `attempted_providers`: ordered list of attempts, including repeated attempts on the same provider.
- `skipped_providers`: providers rejected by circuit admission.
- `retry_count`: attempted count minus count of distinct attempted providers.
- `gateway_latency_ms`: elapsed time inside the gateway generation service.

The normalized response also includes provider name, model, content, provider latency and reported token usage. Cache responses can have null token counts and no provider attempts. A route visualization based on those lists is a summary, not a per-attempt tracing system.

## Caching and rate limiting

Redis is run as a local Docker service with a named data volume. Explicit provider requests can opt in to cache lookup; automatic routing bypasses caching in the current implementation. Cache entries expire using the configured TTL (300 s by default), and cache hits can avoid a new upstream call.

The separate rate limiter uses configured request and window limits (10 per 60 seconds by default). The metrics endpoint exposes allowed/blocked request counts and Redis errors.

Cache-hit counts and lookup counts have different denominators:

- Live cache hit rate is based on total cache lookups.
- Historical cached percentage is based on logged requests.
- A historical non-hit is not automatically a cache miss; it might have bypassed the cache.

## Persistent analytics

PostgreSQL stores gateway request metadata, including identifiers, timestamps, requested/actual providers, HTTP status, success flag, latency, cache/fallback flags, retries, provider attempt lists, token counts and recorded estimated cost.

Historical final-provider aggregation is not equivalent to upstream provider-attempt reliability. A failed request without a recorded final provider remains unattributed instead of being assigned to Gemini or Groq. Cached responses may contribute to a final provider's historical request totals without a new upstream call.

Live counters and circuit states reflect the current gateway process. Historical request logs are durable PostgreSQL records. The developer console polls the live metrics and loads historical data by selected date range; hourly/daily buckets retain real UTC gaps rather than fabricating measurements.

Costs are decimal estimates derived from configured model pricing, not invoices. Unknown values are excluded rather than treated as zero, and cost coverage is displayed explicitly. Provider retries and failed attempts may contribute real costs that are not fully represented by the recorded final-response estimates.

## Deployment boundary

Docker Compose starts Redis and PostgreSQL only, with loopback port mappings and named volumes. FastAPI and Vite are started on the local host. The current developer console does not establish distributed availability, production authentication, tenancy, or a measured SLA.

Future engineering work includes a sustained load test, provider-attempt-level persistence and cost accounting, deterministic mock-provider tests, distributed state synchronization, authenticated deployment, and broader provider support.
