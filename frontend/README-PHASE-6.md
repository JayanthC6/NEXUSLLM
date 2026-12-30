# NexusLLM — Frontend Phase 6: Cost & Usage

Apply after phases 1–5. Stop Vite (Ctrl+C), extract the archive and merge the
contents into NexusLLM/frontend. Replace App.tsx. No .env, backend files,
package.json, lockfile changes or additional npm dependencies.

From frontend:
    npm run build
    npm run lint
    npm run dev

Visit http://localhost:5174/costs.

## Data contracts

- GET /api/v1/analytics/costs?days=7: exact verified summary fields, including
  global input/output/total tokens, cost coverage, currency and pricing note.
- GET /api/v1/analytics/providers?days=7: recorded totals by final provider.
- GET /api/v1/analytics/timeseries?days=7&interval=day: daily recorded buckets.

All three endpoints use the same selected date range. They refresh every 30
seconds and can be refreshed manually. Missing estimates are not interpreted
as zero or actual free requests. Coverage is cost_recorded_requests divided by
total_requests, with no percentage assigned to an empty range. The amount is
shown as the backend decimal string without rounding away small estimates.
Provider-specific input/output token counts are not in the contract; provider
rows use recorded total tokens and cost-record counts instead.

The historical charts show actual UTC buckets only. Missing dates remain gaps.
No cost histogram or estimate is inferred for a null cost bucket. Chart
positions use numeric conversion; the expandable table retains exact amounts.
The backend's pricing_note explains scope and omissions. The page provides
estimates only, not actual provider billing.

## Expected current results (from supplied response; app fetches live data)
- USD 0.0003747 recorded estimated cost
- 1,872 tokens (236 input, 1,636 output)
- 3 of 17 cost records, 17.65% coverage, 14 unknown
- 10 cached requests
- Gemini: 753 tokens and USD 0.0002997
- Groq: 1,119 tokens and USD 0.000075
- Unattributed: no cost estimate

Test date range, manual refresh, daily charts, exact values and themes.
Archive contents and merged relative imports checked; local Windows npm
build/lint and live API integration still require user testing.
