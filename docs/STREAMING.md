# NexusLLM Phase 5B — Native SSE streaming

Native streaming complements (does not replace) the non-streaming APIs. Gemini
uses the native streamGenerateContent endpoint with alt=sse; Groq sends
stream=true to its chat completions endpoint. The gateway does not generate a
complete answer first and split it artificially.

## Endpoints

| Surface | Standalone | Packaged Docker / Render |
|---|---|---|
| Developer Playground | POST /api/v1/chat/stream | POST /gateway/api/v1/chat/stream |
| OpenAI SDK clients | POST /v1/chat/completions with stream=true | POST /gateway/v1/chat/completions with stream=true |

Both are POST SSE responses. The SDK route uses active tenant bearer keys.
The Playground route remains behind the existing hosted Basic-auth boundary
and uses the existing demo/IP quota. Streaming does not read or write the
response cache. The Playground explicitly rejects use_cache=true on this route.
The legacy non-streaming API retains its original caching behavior.

## Stream behavior

- Select provider using the existing routing policy and circuit breakers.
- Apply the same retry classification, retry count and first-content attempt
  timeout as the non-streaming gateway. Retry/fallback is allowed only before
  any visible text; no new provider is called after the first text delta.
- Upstream attempt timeout defaults to 8 seconds until first text. The
  STREAM_TIMEOUT setting defaults to 60 seconds and bounds upstream generation
  across attempts; HTTP client idle timeout and downstream send timeout use
  REQUEST_TIMEOUT. Network backpressure and best-effort logging can extend the
  observed wall-clock duration.
- Provider SSE is parsed incrementally; transport buffers might combine
  multiple tokens per delta. Reasoning/thought fields are not rendered.
- The gateway waits for initial content before starting HTTP 200. Initial
  provider errors return a sanitized HTTP error; auth and quota rejections
  retain their status. A partial failure after headers are sent emits an
  in-band error, never a successful terminal marker.
- The OpenAI-compatible stream uses chat.completion.chunk objects with stable
  ID/created/model, role/content deltas, mapped finish reason, optionally a
  final usage-only chunk, then [DONE]. If usage is unavailable, it remains
  null; no fabricated token counts. SDK compatibility is text generation only.
- Playground SSE data objects use type=start, delta, done, error. The final done
  response contains existing routing/usage metadata without duplicating text.
- Headers X-Nexus-Provider, X-Nexus-Fallback and X-Nexus-TTFT-Ms identify the
  selected provider and first content timing. TTFT measures gateway-observed
  first nonempty text delta from the start of the stream handler (includes
  quota check, retries and upstream wait; excludes earlier auth and browser
  delivery). It is not provider token-level instrumentation.
- The disconnect listener closes the upstream stream and releases the circuit
  probe, including cancellation before the first delta. Cancellation does not
  count as a provider outage. Completed streams are logged as 200; detected
  disconnects as internal 499; generation errors as their mapped logical status,
  even after HTTP 200 headers. Logging is best effort and may lag UI refresh.
- Cancellation does not refund request quota or guarantee upstream billing stops.
  A cancelled/failed stream may have incurred provider cost. Partial token counts
  and costs are deliberately unknown; no final usage is invented.
- Provider metrics count attempts that complete or fail, not client-disconnected
  attempts. TTFT is returned with streaming metadata, not stored in PostgreSQL.
  Per-stream persisted TTFT and richer metrics are future observability work.
- No migrations or new production dependencies. Existing environment and port
  configuration are preserved.

## Local verification (Windows PowerShell)

From the repository root after merging Phase 5A:

```powershell
git switch main
git pull origin main
git status
git switch -c v0.5b-native-streaming
```

Extract the delivered archive and merge its backend, frontend and docs folders
into the project root. Do not overwrite .env files or commit API keys.

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
cd ../frontend
node --experimental-strip-types --test tests/stream.test.mjs
npm run build
npm run lint
cd ..
docker compose up --build -d
docker compose ps
```

Frontend parser tests require Node 22.6 or later (Node 24 recommended).
The bundled example uses the already-configured root NEXUS_WEB_PORT (or 5174);
if using port 8181, open http://localhost:8181/playground.

1. Select Gemini and turn on Stream response. Caching becomes unavailable.
2. Prompt: Explain binary search in three short paragraphs. Confirm that text
   accumulates (provider/proxy buffering can combine deltas), then look for
   HTTP 200, provider, usage and the Time to first text row.
3. Run a longer prompt; press Stop generation. Confirm partial output is
   labelled incomplete and no successful terminal metadata is shown. Check
   Request Logs for the logical 499 if the disconnect reached the server.
4. Select Groq and repeat. A provider failure before first text can fall back;
   verify actual winning provider from response details.
5. Turn streaming off and verify the existing non-streaming path still works.

For the SDK smoke test, issue a new test tenant key (10 requests/minute).
Never paste or screenshot the key outside the hidden prompt.

```powershell
cd backend
python examples/openai_stream_demo.py --model nexus-gemini
python examples/openai_stream_demo.py --model nexus-groq
```

An explicit base URL can be provided with --base-url. Each command consumes a
tenant request and may consume provider quota. Revoke the temporary key after
testing. Rotate any previously exposed administrator or database credentials.

## Verification evidence and limits

- Python 3.12/Linux: 217 automated tests pass; 94.99% scoped line coverage.
  Coverage includes adapters, parser, streaming orchestration and API handler.
- Five Node tests pass using fragmented UTF-8 SSE events; errors, premature EOF,
  and quota rejection are checked.
- TypeScript/Vite build and ESLint pass (existing bundle-size warning).
- Mounted ASGI route tests use simulated upstream providers, SQLite tenant rows
  and mocked Redis. SDK tests exercise the installed OpenAI Python SDK.
- Local Uvicorn loopback test through the packaged Basic-auth middleware: two
  simulated deltas arrived about 1.2 seconds apart, and closing the client
  stream released the upstream and produced a single logical 499 log. This
  demonstrates incremental transport, not real-model performance.
- Integration smoke script extends the existing isolated PostgreSQL/Redis CI
  job to verify native stream quota, usage accounting and hosted auth.
  That job must run in GitHub CI; it was not executed against real services here.
- Real Gemini/Groq streaming, Windows Docker and Render remain manual validation
  steps. Full browser visual testing is pending; the local Chromium executable
  was unavailable in the test environment. This package does not claim a
  production TTFT or streaming throughput result.

References: [Gemini GenerateContent API](https://ai.google.dev/api/generate-content),
[Groq Chat API](https://console.groq.com/docs/api-reference),
[OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat).
