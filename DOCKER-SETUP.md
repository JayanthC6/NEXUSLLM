# NexusLLM — local Docker setup

Install Docker Desktop, open it, and wait until the engine is running. Stop manually started Vite/Uvicorn processes before starting the packaged application. From the repository root:

1. If missing, copy root `.env.example` to `.env` and `backend/.env.example` to `backend/.env`. Supply your own provider keys and PostgreSQL password. Keep existing private files untouched; do not change the password of a previously initialized PostgreSQL volume merely to match an example. Configure `NEXUS_WEB_PORT=8181` in root .env if 5174 is unavailable.
2. Build and start:

   ```powershell
   docker compose up --build -d
   docker compose ps
   ```

3. With port 8181, open http://localhost:8181/ and http://localhost:8181/gateway/docs. Check liveness:

   ```powershell
   Invoke-RestMethod "http://localhost:8181/healthz"
   Invoke-RestMethod "http://localhost:8181/gateway/"
   ```

   Use port 5174 if you did not override it. Migrations run automatically before the web server starts. Redis and PostgreSQL are loopback-bound and use named volumes. The web container uses the internal database/Redis service addresses.

## Optional local observability stack

Set a unique `NEXUS_GRAFANA_PASSWORD` in the root .env and your existing local port overrides. Use both Compose files consistently:

```powershell
docker compose -f docker-compose.yml -f docker-compose.observability.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.observability.yml ps
```

See [OBSERVABILITY.md](docs/OBSERVABILITY.md). On Jayanth's setup, Grafana is localhost:3001 and Prometheus localhost:9091.

## Restart after shutdown

Open Docker Desktop first. From the root, run `docker compose up -d` (or the two-file variant with `up -d` for observability). Use `up --build -d` after changing source code, and `ps` to verify health. To stop, use `docker compose stop` or the same two-file command with `stop`.

Do not use `docker compose down -v` unless you explicitly intend to delete database and cache volumes. Do not print full Compose config with interpolated secrets; use `config --quiet` to validate.

## Separate development workflow

Start only Redis and PostgreSQL: `docker compose up -d redis postgres`. Stop any existing web container if necessary. From backend/, activate the venv, install requirements, then:

```powershell
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 9000
```

In another terminal from frontend/, use your frontend .env with `VITE_API_BASE_URL=http://127.0.0.1:9000` and `VITE_API_DOCS_URL=http://127.0.0.1:9000/docs`, then `npm ci` and `npm run dev`. The standalone services are for local development only. For protected/public hosting use the combined `app.web:app` image, not app.main:app.

For cloud deployment see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
