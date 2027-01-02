# NexusLLM v0.5 — OpenAI-compatible text API

## Purpose

An application using the OpenAI Python SDK can send text conversations to NexusLLM by changing its base URL, API key and model alias. NexusLLM does not forward requests to the OpenAI service and does not require an OpenAI account or OpenAI API key. Its existing Gemini and Groq adapters handle the generation.

The compatibility routes reuse the existing tenant authentication, Redis request quota, resilient routing and PostgreSQL usage logging pipeline. The legacy non-streaming console and endpoints remain supported. For native streaming, see [STREAMING.md](STREAMING.md). No migration or new production dependency is needed.

## Install from the project root

1. Verify that Phase 4 is merged into your local `main` and your working tree is clean.
2. `git switch -c v0.5-openai-compat`
3. Extract the update archive and copy the **contents** into the project root (`backend/` and `docs/`), replacing matching source files when prompted. Never replace or upload your `.env` files.
4. In the backend virtual environment, run:

   ```powershell
   cd backend
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements-dev.txt
   python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
   cd ..
   docker compose up --build -d
   docker compose ps
   ```

The SDK is installed in the development environment only. The production image continues to use `backend/requirements.txt`.

## Local manual smoke test

In the API Keys page, create a dedicated tenant (e.g. SDK Demo, 10 requests/minute) and issue an API key. Do not show or send the raw key. Use the existing admin key configured in the backend environment; rotate any key that was previously exposed. In PowerShell:

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python examples/openai_sdk_demo.py
```

Paste the tenant key at the hidden prompt and press Enter. No characters may appear; that is normal. Expected: list of three model aliases, provider, actual model, stop reason, generated response and provider-reported usage (when available). A local provider call requires valid configured Gemini/Groq credentials and may consume provider quota. If a provider fails, inspect Docker logs without exposing secrets.

## API contract

| Endpoint | Standalone backend | Combined Docker/Render |
|---|---|---|
| Models | GET /v1/models | GET /gateway/v1/models |
| Completion | POST /v1/chat/completions | POST /gateway/v1/chat/completions |

Both routes require an active NexusLLM tenant bearer key. On the packaged app, only these two exact method/path pairs bypass the console's Basic authentication and instead require tenant authentication. The admin routes remain behind their existing protections. A model-list request authenticates but does not consume a chat quota.

Supported routing aliases:

| Alias | Routing |
|---|---|
| nexus-auto | Existing automatic provider selection |
| nexus-gemini | Prefer Gemini; eligible failures can fall back to Groq |
| nexus-groq | Prefer Groq; eligible failures can fall back to Gemini |

The response `model` is the actual winning provider model. Headers `X-Nexus-Provider` and `X-Nexus-Fallback` expose routing metadata; the content of the prompt is not included in these headers.

Supported fields:
- `model` (one of the three aliases).
- `messages` (plain-text system/user/assistant; optional leading system messages followed by alternating user and assistant turns ending in user). Maximum 64 messages and 20,000 characters in total. The client supplies history each time; no conversation state is stored.
- `temperature` (0–1, default 0.7).
- `max_completion_tokens` or legacy `max_tokens` (choose one, 1–4096, default 512). This maps to the existing upstream provider limit; provider-specific token accounting semantics may differ.
- `n=1`; `stream=false` (default) or `stream=true`. Optional `stream_options: {"include_usage": true}` is accepted only with streaming.

Gemini receives system instructions and structured user/model turns; Groq receives the original structured roles. Normal provider STOP/length reasons are mapped rather than guessed. Missing usage is represented as null, not fabricated zero counts. Unsupported fields and roles return 400 with an OpenAI-shaped error envelope. The compatibility route preserves 401, 429 (including Retry-After), 502, 503 and 504 errors from tenant/gateway processing.

Caching is intentionally disabled for this new endpoint so that multi-turn conversation requests cannot collide with the legacy single-prompt cache. The existing tenant chat endpoint continues to have isolated response caching. Tools/function calling, structured outputs, multimodal messages, embeddings, full model-catalog parity and other OpenAI endpoints are not implemented in this milestone.

## SDK example

```python
from getpass import getpass
from openai import OpenAI

with OpenAI(
    base_url="http://localhost:5174/gateway/v1",
    api_key=getpass("NexusLLM tenant API key: "),
    max_retries=0,
    timeout=45,
) as client:
    response = client.chat.completions.create(
        model="nexus-auto",
        messages=[{"role": "user", "content": "Explain binary search."}],
        max_completion_tokens=512,
    )
    print(response.choices[0].message.content)
```

For the deployed app, change the base URL to your HTTPS host plus `/gateway/v1` and issue an independent tenant key there. Do not commit credentials. Remember that revoking a tenant key does not revoke a provider key.

## Test evidence

Development verification: Python 3.12/Linux, 179 automated tests passed, 93.97% scoped line coverage (expanded to include the new compatibility schema and router). An actual OpenAI Python SDK 3.77.0 client exercised the mounted API contract in-process, with simulated provider/Redis I/O and SQLite tenant rows. Tests cover role translation, validation, errors, fallback, quota sharing, revocation, model aliases, usage mapping and the hosted authentication boundary. The existing CI PostgreSQL/Redis integration smoke script is extended to verify the new routes as well; it must run in CI against isolated real services. No real provider calls, Windows Docker deployment or Render deployment were verified during package creation.

References: [OpenAI Chat Completions API](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/), [Gemini Generate Content](https://ai.google.dev/api/generate-content), [Groq API](https://console.groq.com/docs/api-reference).


### Configurable local port

The default web port is 5174. If Windows reserves this port,
set NEXUS_WEB_PORT=8181 in the root .env file.
Both Docker Compose and the SDK demonstration script
use this configuration.
