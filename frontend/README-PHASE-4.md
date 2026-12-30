# NexusLLM — Frontend Phase 4: Live Monitoring

Apply after Phases 1–3. Stop Vite, extract, and merge the contents of
NexusLLM-frontend-phase4 into NexusLLM/frontend. Replace matching files.
No new dependencies, .env, package.json, lockfiles, or backend changes.

From frontend:
    npm run build
    npm run lint
    npm run dev

Visit http://localhost:5174/monitoring.

## Data and refresh
- /health, /api/v1/circuits, /api/v1/metrics: 10 second polling per active page.
- /api/v1/providers: live provider registry, 30 seconds.
- /api/v1/analytics/overview, /api/v1/analytics/requests,
  /api/v1/analytics/timeseries: historical, 30 seconds.
- Time-series query uses confirmed days range and interval=hour|day.
  It supports raw JSON arrays or the observed PowerShell value/Count envelope.
- Request volume uses successful/failed counts from the same recorded bucket.
  UTC interval spacing retains gaps; latency lines only join measured adjacent
  buckets. Unknown latency is not plotted as zero. Exact data is in the
  expandable bucket table.
- Live cache hit rate is based on real cache lookups. A dash indicates no
  reported values/no lookups. Historical totals come from the overview endpoint;
  cached and rate-limited requests are historical log records.
- Model names are last observed from the latest six logs, not current configured
  models. No fake failure threshold, recovery cooldown or P95 added.

## Test
1. Check Gateway status Alive, circuit states and session counters.
2. Compare successful/failed counts, cache and rate counters with /api/v1/metrics.
3. Compare charts and bucket details with /api/v1/analytics/timeseries?days=7.
   The sample had Dec 28 and Dec 30: the space for Dec 29 is a gap, not invented
   telemetry. Daily latency points are 724.72 ms and 5352 ms in that output.
4. Switch Hourly/Daily and date range. Use Refresh, test the existing themes.
5. Observe missing telemetry after a backend restart; historical data persists.
   Do not force paid traffic just to test failure states.
6. Check that other three pages still work.

Archive contents and relative imports verified. Full npm build/lint and live
integration require your local Windows environment.
