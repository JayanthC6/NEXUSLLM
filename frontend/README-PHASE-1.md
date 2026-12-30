# NexusLLM — Frontend Phase 1

This package contains complete React + TypeScript source files, the Vite config,
an HTML entry point, stylesheet and environment template. It is an overlay for
your existing Vite project, not a replacement for your whole project. It does
not contain a package.json, lockfile, node_modules, backend files or secrets.

## Apply on Windows

1. Stop your Vite server if it is running (Ctrl+C). Keep FastAPI and Docker running.
2. Download and extract this archive. Copy the contents of the extracted
   NexusLLM-frontend-phase1 folder into
   C:\Users\jayanth\OneDrive\Desktop\NexusLLM\frontend.
   Merge the src folder and replace files with the same names. Keep your current
   package.json, lockfile and actual .env. The existing App.css and sample assets
   can remain unused.
3. Check your existing frontend/.env:
   VITE_API_BASE_URL=http://127.0.0.1:9000
4. The API Documentation link defaults to the originally requested
   http://127.0.0.1:8000/docs. Windows previously reserved port 8000, so if you
   choose to use the working backend address for documentation too, add:
   VITE_API_DOCS_URL=http://127.0.0.1:9000/docs
5. Run npm run build and npm run lint from frontend. If successful, run npm run dev.
6. Open http://localhost:5174/.

## Tests to perform

- Compare Overview with the supplied Stitch screenshot.
- Historical KPIs should match GET /api/v1/analytics/overview?days=7.
- Recent requests should match GET /api/v1/analytics/requests?days=7&page=1&page_size=6.
- Change the date range and refresh. The app uses the 1, 7, 30 and 90 day filters.
- Check both circuit states against GET /api/v1/circuits. Circuit and cache
  metrics refresh every 10 seconds; historical panels every 30 seconds.
- Select Light, Dark and System; reload and navigate to another sidebar page.
  The preference should persist, and System should follow the OS color scheme.
- Verify API Documentation opens in a new tab at the configured URL.
- Stop FastAPI temporarily to observe panel error messages; restart and retry.
- Choose a time range with no request history to verify an empty state (if your
  database has data in every available range, don't delete logs just to test).
- Other pages are intentionally placeholders until this first phase is approved.

## Metric semantics

No mock or sample values are used. Live cache hit rate comes from live /metrics;
the historical Cached KPI is cached requests divided by all logged requests.
The cache ring shows "No lookups yet" if the backend restarted and has no live
cache lookups. Request rows show "NO HIT" for non-cached responses because the
historical backend does not distinguish cache bypasses from misses per request.
Costs are recorded estimates, not actual billing; null is shown as an em dash.
The orbit uses the configured provider registry and live circuits; model labels
are last observed models in the visible recent history, not guaranteed current
configuration. If absent, "Model not reported" is displayed. "Last route" is
the most recent successful non-cache call found in the six returned records,
not a live traffic trace. The implementation matches the current two-provider
layout; additional providers will need an expanded orbit layout.

## Verification scope

Relative source imports and archive contents were checked. This workspace does
not have your frontend node_modules or your Windows FastAPI service; no claim
is made that the app has already passed npm build, lint or browser integration
tests on your machine. Please run the local tests before we proceed.
