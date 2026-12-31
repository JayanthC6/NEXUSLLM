# Build the frontend once; no Node.js server is needed at runtime.
FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_BASE_URL=/gateway
ENV VITE_API_DOCS_URL=/gateway/docs
RUN npm run build

# Serve the React build and FastAPI from a single Python process.
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=9000
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=frontend-build /build/dist /app/web-dist
EXPOSE 9000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.web:app --host 0.0.0.0 --port \"$PORT\""]
