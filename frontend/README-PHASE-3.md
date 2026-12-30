# NexusLLM — Frontend Phase 3: Providers

Apply after the Phase 1 and Phase 2 overlays. Stop Vite with Ctrl+C, extract
the archive, then merge the CONTENTS of NexusLLM-frontend-phase3 into your
existing NexusLLM/frontend folder. Replace App.tsx when Windows prompts.
The archive does not include .env, package.json, lockfiles or backend changes.
No new npm packages are needed. Keep your existing .env (backend port 9000).

From frontend:
    npm run build
    npm run lint
    npm run dev

Open http://localhost:5174/providers.

## Contract
- Provider names: GET /api/v1/providers
- Circuit states: GET /api/v1/circuits
- Live, process-local telemetry: GET /api/v1/metrics
- Historical request aggregates: GET /api/v1/analytics/providers?days=7
- Last observed models: GET /api/v1/analytics/requests?days=7&page=1&page_size=6

Provider analytics accepts either the direct JSON array or the value/Count
wrapper observed in the PowerShell output. The returned rows, not Count, are
used to populate the table. Historical aggregation is by final provider, not
every attempted provider. Cache-hit requests are included in historical data.
Unattributed requests remain separate. Live absent metrics are unavailable,
not fabricated zeroes. The date selector affects history and recent model
observations only. Circuits and live telemetry refresh every 10 s, historical
data and registry every 30 s.

The supplied contract does not expose configured model, failure thresholds,
cooldown seconds or per-provider P95. Those sample values are not hardcoded.
Recovery readiness and probe status come directly from the circuit endpoint.
A future non-secret settings/config endpoint can expose the missing fields.

## Verification
1. Check provider names and circuit states against /api/v1/providers and
   /api/v1/circuits.
2. Compare live rows against /api/v1/metrics. After restart or before any provider
   requests, dash is expected for unreported data.
3. Compare historical rows against /api/v1/analytics/providers?days=7.
   The date selector and refresh must update history; unattributed rows remain
   separate. Live telemetry is unaffected by date range.
4. Verify light/dark/system and navigate back to both implemented pages.
5. Check errors by stopping FastAPI temporarily if convenient; restart and retry.
   Do not generate paid LLM traffic solely to force a circuit state.
6. Last observed models may be unavailable if a provider wasn't among the latest
   six requests. This is not a configuration error.

The archive contents and relative source imports were verified. The actual
Windows npm build, lint and integration tests still need to be run locally.
