# NexusLLM v0.7 — UI and developer experience

This milestone builds on Phase 6 (merge commit `58ded87`). It retains the existing console design and API contracts; no new dependencies, database migrations, secrets or external services are required.

## Changes

- Playground example prompts and Ctrl/Command+Enter submission.
- Response details show provider-reported finish reasons. An HTTP 200 response can still be truncated; `length` raises an explicit warning. Missing finish reasons are not guessed.
- Cancelled and interrupted streams retain received text. Provider and TTFT metadata are retained where observed; unavailable final token counts remain unavailable.
- Response correlation: read `X-Nexus-Trace-Id` and `X-Nexus-Request-Id` on buffered and streaming responses, including HTTP rejections carrying headers. Copy either ID to the clipboard. Clear them on the next request or Clear. If the server never sent headers (e.g. early cancellation), the console cannot know these IDs. The correlation request ID is not the PostgreSQL request-log record ID.
- Markdown fenced code blocks display a language label and individual copy controls, with accessible feedback and scrolling. Model content remains inert; external images are omitted and HTML is not executed. No new syntax-highlighting library is introduced.
- Developer examples: copy current native request JSON or a Python OpenAI SDK example that uses the active base URL, routing alias, prompt, temperature, token limit and stream setting. SDK authentication asks for a tenant key via getpass, uses no actual secret from the UI, and disables client retries to avoid double calls. Unlike the native console route, the compatibility API does not cache responses and limits text content to 20,000 characters. The examples are drafts, not captured wire payloads or automatically executed calls.
- Responsive Playground adjustments, sticky response details on wide screens, improved theme selection contrast, scrollable mobile navigation, Escape-to-close and hidden off-screen navigation removed from keyboard traversal.
- Route-level lazy loading with a loading state inside the existing layout. Playground context remains above the routes so navigation does not reset its state.
- Default gateway version reflects the v0.7 milestone. An explicitly configured APP_VERSION environment variable still takes precedence.
- GitHub Actions frontend quality workflow: locked npm dependencies, Node 22, frontend tests, ESLint and packaged TypeScript/Vite build.

## Install and run (Windows)

From the project root, verify a clean Phase 6 main and create a branch:

```powershell
git switch main
git pull origin main
git status
git switch -c v0.7-developer-experience
```

Extract the update ZIP and copy its contents into the project root, including the hidden `.github` directory. Replace matching files. Do not move or overwrite your own environment files.

Frontend tests (use a current Node 22.x release, at least 22.18, or Node 24):

```powershell
cd frontend
npm ci
npm test
npm run lint
npm run build
cd ..
```

Backend regression tests:

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
cd ..
```

Rebuild the existing combined application and monitoring stack from the project root:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.observability.yml ps
```

Wait until the web container reports healthy. Use the existing exposed web port (8181 on Jayanth's Windows development machine).

## Local smoke test checklist

1. Open http://localhost:8181/playground and refresh. Sidebar version defaults to v0.7.0.
2. Select an example prompt, choose Gemini, enable streaming, choose 1024 tokens and submit using Ctrl+Enter while the prompt has focus.
3. Verify Markdown rendering, code-block copy, response metadata, finish reason and trace/request correlation IDs. Paste the copied trace ID in Grafana Explore (Tempo) and verify the matching gateway span. If telemetry is disabled, traces may not be stored even when a header exists.
4. Use a low maximum-token setting (e.g. 32) and a prompt requesting a long answer to exercise provider-reported length behavior. Output and finish reason depend on the provider; the warning is shown only for a reported length reason. It is also covered by deterministic frontend tests.
5. Start a longer stream, stop after text appears, and verify that partial output and observed metadata remain. Cancel before the first chunk and verify absent IDs are not fabricated. Run a new request and check that previous IDs do not leak into it. Clear resets metadata.
6. Expand Developer examples. Verify the JSON reflects current settings; change provider, streaming and max tokens, and confirm the example updates. Open Python SDK and copy the code if useful. For a real SDK call, use a dedicated tenant key and the existing installed SDK; do not expose the key in screenshots or commit it. Running a code sample can consume provider quota; copying alone does not.
7. Navigate to other console pages and back to Playground, including during a stream. Refresh a deep-linked route. Check dark/system/light themes and use browser responsive device mode to inspect a narrow viewport.
8. Check the new Frontend quality workflow along with existing backend and tenant integration workflows before merging.

## Verification and limits

Development validation in the Linux workspace with Node 24.24.0 and existing locked frontend dependencies: 16 frontend tests (5 existing stream parser and 11 new developer-tools tests), ESLint and packaged production build passed. The tests exercise actual client modules with mock HTTP/stream responses, correlation headers, finish reasons, request building, SDK examples and server-rendered React components. Generated Python examples were checked with Python's parser. Backend 228 tests passed with 95.13% scoped coverage; no real provider requests were made during package development.

Route chunks were produced by the production build; no benchmark of browser load time is claimed. Browser interaction/visual verification, fresh Windows npm ci, Docker and GitHub-hosted CI execution remain the local/repository smoke tests above. No production deployment is performed by this update.
