# NexusLLM v1.0 release checklist

## Scope

Final portfolio release adds opt-in public demo access, global and client admission quotas, bounded native requests, visible limits and a consistent gateway version. It preserves tenant authorization, native streaming, fallback/circuit behavior, existing console design, local observability and DB migrations. No new dependencies, database migration or mandatory cloud service.

## Validate the patch

From the project root after the v0.7 PR is merged:

```powershell
git switch main
git pull origin main
git status
git switch -c v1.0-release
```

Extract the full-file patch into the root, replacing only the archive's files. Never overwrite the private `.env` files. In **backend/.env**, set `APP_VERSION=1.0.0` (or remove an existing APP_VERSION line so default applies). Leave `NEXUS_PUBLIC_DEMO=false` for normal local operation.

```powershell
cd backend
.\venv\Scripts\Activate.ps1
python -m pytest --cov --cov-report=term-missing --cov-fail-under=90
cd ../frontend
npm ci
npm test
npm run lint
npm run build
cd ..
docker compose -f docker-compose.yml -f docker-compose.observability.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.observability.yml ps
```

Verify local http://localhost:8181 and /gateway/docs (or configured port) display v1.0.0. Run one short prompt in the Playground. Check normal private/local behavior and admin lock screen. On an isolated demo-only environment, configure the public settings in [DEPLOYMENT.md](DEPLOYMENT.md), restart, and run the acceptance checklist. Do not enable the public mode on private resources.

## Merge and publish

Before committing check:

```powershell
git status --short
git ls-files -- .env backend/.env frontend/.env
```

The second command should have no output. Stage the reviewed source/docs/test files only, not secrets or build outputs. Commit and push the release branch:

```powershell
git add README.md DOCKER-SETUP.md docs/DEPLOYMENT.md docs/RELEASE.md docs/testing.md backend/.env.example backend/.coveragerc backend/app/core/config.py backend/app/core/public_demo.py backend/app/main.py backend/app/web.py backend/app/api/chat.py backend/tests/automated/conftest.py backend/tests/automated/test_public_demo.py backend/tests/integration/tenant_smoke.py frontend/src/types/gateway.ts frontend/src/components/layout/AppLayout.tsx frontend/src/pages/Playground.tsx frontend/src/pages/ApiKeys.tsx
git commit -m "feat: release NexusLLM v1.0 with bounded public demo"
git push -u origin v1.0-release
```

Open a pull request into main, wait for backend/frontend and isolated integration CI checks, review changes, then merge. Switch to main and pull. Deploy merged main using [DEPLOYMENT.md](DEPLOYMENT.md); validate the real hosted URL before announcing.

Only after a successful deployment and review, create and push the release tag:

```powershell
git switch main
git pull origin main
git tag -a v1.0.0 -m "NexusLLM v1.0.0"
git push origin v1.0.0
```

If a v1.0.0 tag already exists, inspect it instead of replacing it. Create a GitHub release from this tag, summarizing verified features and the access policy. Include the live HTTPS link in README/release description only after verifying it. Useful screenshots: Overview, cached/buffered response, streaming with TTFT, fallback trace in local Grafana and the developer SDK tab. Crop browser bookmarks and other personal context; never share authorization headers, private keys or provider secrets.

## Evidence for this package

- 238 automated backend tests passed; scoped line coverage 95.38% (minimum threshold 90%).
- 16 frontend tests passed; ESLint and production TypeScript/Vite build passed.
- Public demo tests run with mocked Redis/provider I/O, including real FastAPI packaged-app routing, SSE and disconnect replay. The isolated integration smoke script is extended to verify atomic quota behavior against real Redis in CI.
- No actual Windows/Docker build, Render deployment, real Redis integration execution or upstream provider usage was performed in this package-building environment. Those checks remain release acceptance gates.
