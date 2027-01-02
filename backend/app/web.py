"""Combined frontend and API app, used only for the packaged deployment."""

import base64
import binascii
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.main import app as gateway
from app.core.config import settings
from app.core.public_demo import public_surface

DIST = Path(__file__).resolve().parents[1] / "web-dist"
INDEX = DIST / "index.html"

if not INDEX.is_file():
    raise RuntimeError("React build not found. Build and run the root Dockerfile.")

DEMO_USERNAME = os.getenv("DEMO_USERNAME", "demo")
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "")
REQUIRE_AUTH = bool(os.getenv("RENDER")) or (
    os.getenv("NEXUS_REQUIRE_AUTH", "").lower() in {"1", "true", "yes"}
)

if (REQUIRE_AUTH or settings.NEXUS_PUBLIC_DEMO) and len(DEMO_PASSWORD) < 16:
    raise RuntimeError(
        "Hosted console requires a DEMO_PASSWORD of at least 16 characters."
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Mounted FastAPI applications do not automatically run their lifespans.
    async with gateway.router.lifespan_context(gateway):
        yield


app = FastAPI(
    title="NexusLLM Developer Console",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


def authorized(header: str) -> bool:
    try:
        scheme, encoded = header.split(" ", 1)
        if scheme.lower() != "basic":
            return False
        decoded = base64.b64decode(encoded, validate=True).decode("utf-8")
        username, password = decoded.split(":", 1)
    except (ValueError, UnicodeError, binascii.Error):
        return False

    valid_user = hmac.compare_digest(
        username.encode("utf-8"), DEMO_USERNAME.encode("utf-8")
    )
    valid_password = hmac.compare_digest(
        password.encode("utf-8"), DEMO_PASSWORD.encode("utf-8")
    )
    return valid_user and valid_password


@app.middleware("http")
async def protect_hosted_console(request: Request, call_next):
    # Passwords are supplied through server-side environment variables only.
    # Health probes are public but disclose no application data.
    bearer_endpoint = (request.method, request.url.path) in {
        ("POST", "/gateway/api/v1/tenant/chat"),
        ("GET", "/gateway/api/v1/tenant/usage"),
        ("GET", "/gateway/v1/models"),
        ("POST", "/gateway/v1/chat/completions"),
    }
    public_endpoint = settings.NEXUS_PUBLIC_DEMO and public_surface(request.method, request.url.path)
    if DEMO_PASSWORD and request.url.path != "/healthz" and not bearer_endpoint and not public_endpoint:
        if not authorized(request.headers.get("authorization", "")):
            return PlainTextResponse(
                "Demo authentication required.",
                status_code=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="NexusLLM Demo", charset="UTF-8"',
                    "Cache-Control": "no-store",
                },
            )
    response = await call_next(request)
    if DEMO_PASSWORD or bearer_endpoint:
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/healthz", include_in_schema=False)
async def healthz():
    return {"status": "healthy"}


@app.get("/docs", include_in_schema=False)
async def docs_redirect():
    return RedirectResponse("/gateway/docs")


# Preserve the existing FastAPI app, endpoints, Swagger and OpenAPI.
app.mount("/gateway", gateway)
app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
async def serve_frontend(path: str):
    candidate = (DIST / path).resolve()
    if not candidate.is_relative_to(DIST.resolve()):
        raise HTTPException(status_code=404, detail="Not found")

    if candidate.is_file():
        return FileResponse(candidate)

    # Do not return HTML for missing images, scripts, or other static assets.
    if Path(path).suffix:
        raise HTTPException(status_code=404, detail="File not found")

    # React Router handles navigation and browser refreshes on UI routes.
    return FileResponse(INDEX, headers={"Cache-Control": "no-cache"})
