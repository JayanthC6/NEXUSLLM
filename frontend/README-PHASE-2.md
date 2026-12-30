# NexusLLM — Frontend Phase 2: LLM Playground

Apply this **overlay** after Phase 1. Stop the frontend dev server. Extract the
archive, open the NexusLLM-frontend-phase2 folder, then copy its contents
into your existing NexusLLM/frontend folder. Merge src and replace App.tsx.
All other source files from Phase 1 remain in place. No new dependencies,
.env, package.json, backend changes or lockfiles are included.

Keep FastAPI at port 9000 and Docker running. Preserve your frontend/.env:
    VITE_API_BASE_URL=http://127.0.0.1:9000
    VITE_API_DOCS_URL=http://127.0.0.1:9000/docs

From frontend:
    npm run build
    npm run lint
    npm run dev

Open http://localhost:5174/playground or click LLM Playground.

## Tests

1. Auto routing, temperature 0.2, max tokens 1024, enter a short prompt.
   Generate response; wait for the actual POST /api/v1/chat result. Check
   provider, model, gateway/provider latencies, tokens, fallback and retry data.
2. Choose Groq, enable caching, then generate twice with exactly the same prompt,
   temperature and max tokens, within the Redis TTL. If the first result was
   cacheable, the second should be a cache hit (the first may already be cached).
   Cache hits may have null tokens and no provider attempts.
3. Choose Gemini or Auto, disable cache, generate a different short prompt.
   The observed provider may differ from the requested one if fallback occurs.
4. Copy the result and paste it somewhere safe. Clear resets prompt and response,
   not the request settings.
5. Try each theme and check responsive layout. Test blank prompt and invalid
   token values; Generate stays disabled.
6. If testing an unavailable backend, stop FastAPI temporarily, submit or reload,
   then restart it and retry. No POST is retried automatically in the frontend.
   Don't deliberately consume rate limits or provider credits just to force an error.
7. Return to Overview and verify refreshed request history and metrics.

## Contract and design differences

This uses the actual chat request and response fields already supplied during
backend testing. Provider options come from GET /api/v1/providers, not a hardcoded
sample model list. Request temperature is limited to 0–1 (the Stitch sample had
0–2); maximum tokens is 1–4096. Auto routing bypasses caching in the current
backend design, so the cache switch is unavailable with Auto. Request path is a
summary of actual response metadata, not a timestamped trace. A non-hit is not
necessarily a cache miss. Null token counts remain unavailable, not zero. No
estimated cost is shown because the chat response does not contain cost. Output
is plain text with line breaks, not interpreted Markdown or executable HTML.
The browser waits up to 35s to accommodate gateway processing; the backend still
owns its configured deadline. No frontend auto retry on POST.

Only static source and archive verification are possible in this workspace.
Run npm build/lint and live requests locally before proceeding.
