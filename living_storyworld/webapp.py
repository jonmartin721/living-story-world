from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from .api import (
    chapters,
    characters,
    corrections,
    export,
    generate,
    images,
    narration,
    sample,
    search,
    settings,
    worlds,
)
from .exceptions import describe_error
from .providers.local import is_home_host
from .world import DamagedWorldError


def get_base_path() -> Path:
    """Get base path for bundled app (PyInstaller) or development."""
    if getattr(sys, "frozen", False):
        # Running in PyInstaller bundle
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    else:
        # Running in normal Python
        return Path(__file__).parent


# Security headers middleware


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to all responses."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "font-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        if os.environ.get("ENVIRONMENT") == "production":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response


class SameSiteWritesMiddleware(BaseHTTPMiddleware):
    """Stop other websites open in the same browser from changing worlds or settings.

    CORS alone does not cover this: a cross-site POST without a JSON body is still sent.
    """

    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
            page = urlparse(origin)
            # The same address is not enough: a website can point its own name at this computer.
            own_page = page.netloc == request.headers.get("host") and is_home_host(page.hostname or "")
            local = page.hostname in {"localhost", "127.0.0.1", "::1"}
            if not (own_page or local or origin in allowed_origins):
                return JSONResponse(
                    {"detail": "This request came from another website."}, status_code=403
                )
        return await call_next(request)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events."""
    # Startup
    from .settings import get_available_text_providers, load_user_settings
    from .storage import WORLDS_DIR, delete_leftovers

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    # It logs every request it sends
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    settings = load_user_settings()

    if not get_available_text_providers(settings):
        logging.warning("%s needs an API key. Add one in Settings.", settings.text_provider)

    # Check writable directories
    try:
        WORLDS_DIR.mkdir(parents=True, exist_ok=True)
        test_file = WORLDS_DIR / ".write_test"
        test_file.write_text("test")
        test_file.unlink()
        logging.info(f"WORLDS_DIR is writable: {WORLDS_DIR}")
    except Exception as e:
        logging.error(f"WORLDS_DIR not writable: {e}")
        raise RuntimeError(f"Cannot write to worlds directory: {e}")

    delete_leftovers()
    logging.info("Configuration validation complete")

    allowed_origins_str = os.environ.get(
        "ALLOWED_ORIGINS",
        "http://localhost:8001,http://127.0.0.1:8001,http://localhost:9999,http://127.0.0.1:9999",
    )
    allowed_origins_list = [
        origin.strip() for origin in allowed_origins_str.split(",") if origin.strip()
    ]
    logging.info(f"Allowed CORS origins: {', '.join(allowed_origins_list)}")

    yield


app = FastAPI(
    title="Living Storyworld",
    description="Web interface for Living Storyworld narrative generator",
    version="3.2.1",
    lifespan=lifespan,
)

# Format: comma-separated list of allowed origins
# Default: localhost for development
allowed_origins_str = os.environ.get(
    "ALLOWED_ORIGINS",
    "http://localhost:8001,http://127.0.0.1:8001,http://localhost:9999,http://127.0.0.1:9999",
)
allowed_origins = [
    origin.strip() for origin in allowed_origins_str.split(",") if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],  # Explicit methods only
    allow_headers=["Content-Type", "Authorization"],  # Explicit headers only
    max_age=600,  # Cache preflight requests for 10 minutes
)

@app.exception_handler(DamagedWorldError)
async def explain_damaged_world(request: Request, exc: DamagedWorldError) -> JSONResponse:
    return JSONResponse({"detail": f"This world can't be opened. {describe_error(exc, '')}"}, status_code=409)


app.add_middleware(SameSiteWritesMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

# Include API routers
app.include_router(worlds.router)
app.include_router(sample.router)
app.include_router(chapters.router)
app.include_router(images.router)
app.include_router(characters.router)
# After the characters, since an id can have slashes in it.
app.include_router(corrections.router)
app.include_router(narration.router)
app.include_router(export.router)
app.include_router(search.router)
app.include_router(settings.router)
app.include_router(generate.router)

# TODO: This serves ALL world files without auth - fine for single-user but needs
# rethinking for multi-tenant. Maybe use signed URLs or session-based access control?
from .storage import WORLDS_DIR  # noqa: E402

app.mount("/worlds", StaticFiles(directory=str(WORLDS_DIR), check_dir=False), name="worlds")

# Serve frontend static files
web_dir = get_base_path() / "web"
if web_dir.exists():
    app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

# Root endpoint serves the main HTML


@app.get("/")
async def index():
    """Serve the main web interface"""
    html_path = get_base_path() / "web" / "index.html"
    if html_path.exists():
        return FileResponse(html_path)
    return {"message": "Living Storyworld API", "docs": "/docs"}


@app.get("/licenses.txt", response_class=PlainTextResponse)
def licenses() -> str:
    """The licenses of the packages in the interface, and in the download also of the ones behind it."""
    files = (get_base_path() / "licenses.txt", get_base_path() / "web" / "licenses.md")
    return "\n\n".join(file.read_text(encoding="utf-8") for file in files if file.exists())


@app.get("/api/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "ok", "service": "Living Storyworld"}
