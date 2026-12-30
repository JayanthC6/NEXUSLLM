# NexusLLM — Frontend Phase 5: Request Logs

Apply after phases 1–4. Stop Vite (Ctrl+C), extract the archive, and merge the
contents of NexusLLM-frontend-phase5 into NexusLLM/frontend. Replace matching
files. The archive contains no .env, package.json, lockfile or backend changes.
No new dependencies.

From frontend:
    npm run build
    npm run lint
    npm run dev

Visit http://localhost:5174/requests.

## Backend contract
GET /api/v1/analytics/requests with actual supported query parameters:
- days (1–365)
- page (1–10000)
- page_size (1–100)
- provider (gemini, groq, unattributed; omitted for all)
- status_code (100–599; omitted for all)

Filtering and pagination are performed by FastAPI/PostgreSQL, not by filtering
one loaded frontend page. The status filter accepts any supported HTTP status
and is applied by the Apply status button or Enter. Other filters apply
immediately. Filter changes reset the page and selected request. The first
visible row is selected by default, and clicking a row/request ID opens its
details. Selection stays if the ID remains on refresh. Copy full request ID
uses the browser clipboard.

The table uses recorded gateway end-to-end latency and estimated cost, with
full details for model, requested/final provider, provider latency, input/output
tokens, status, error type, cache, retry and fallback information. Null token
or cost data stays unavailable rather than becoming zero. No-cache-hit does
not necessarily mean a miss. Unattributed indicates no recorded final provider.

The request path is built from the logged attempted/skipped provider arrays and
flags, not a fictional timed trace. Rate limit blocked is displayed only for
HTTP 429 plus the recorded RateLimitExceeded error_type. Prompt and response
text are not part of the request history schema and are not displayed.

## Test
1. All providers / Last 7 days should show your recent records.
2. Select Groq, Gemini or Unattributed and compare totals with the API.
3. Type 429 and Apply status, then inspect a rate-limit row (if present).
4. Reset filters, choose 5 per page, and exercise Next/Previous.
5. Click a successful and a failed request and check the details and copied ID.
6. Test date ranges, manual Refresh, themes and no matching records.
7. Confirm completed pages remain functional.

Archive contents and all merged relative imports verified. Full Windows
npm build/lint and integration remain for your local test.
