# NexusLLM — one-command local setup

Copy the files in this archive into the existing NexusLLM repository root.
Replace docker-compose.yml, add Dockerfile, .dockerignore and backend/app/web.py.
Do not replace the backend or frontend directories themselves. Keep all .env
files (including root .env and backend/.env), source code and volumes intact.

1. Open Docker Desktop. Stop any manually started Vite and Uvicorn processes
   with Ctrl+C in their respective terminals.
2. From the NexusLLM root, run:

   ```powershell
   docker compose up --build -d
   ```

3. Check:

   ```powershell
   docker compose ps
   docker compose logs --tail 80 web
   Invoke-RestMethod "http://127.0.0.1:8080/gateway/health"
   Invoke-RestMethod "http://127.0.0.1:8080/gateway/api/v1/analytics/overview?days=7"
   ```

4. Open http://localhost:8080/ and test Overview, Playground, cache, theme,
   Request Logs, currency, and page refresh. Swagger is at
   http://localhost:8080/gateway/docs (also /docs).

Migrations are run automatically by the web container before it starts.
The root POSTGRES_PASSWORD must match the password of the existing database.
Compose supplies the correct internal database and Redis hostnames; the old
local development settings are not changed. The original app.main:app and
Vite development workflow remain available.

Stop the services with `docker compose stop`. Start existing containers
with `docker compose up -d`, or run the build command after code changes.
Do NOT run `docker compose down -v` — that deletes the database/cache volumes.

For a public cloud deployment, the app includes optional HTTP Basic demo
authentication. The hosted instance will require a strong DEMO_PASSWORD
(16+ characters), and DEMO_USERNAME defaults to demo. Use HTTPS and set
secrets only in the hosting dashboard. The free cloud database and Redis
connection configuration will be set up separately after local validation.
