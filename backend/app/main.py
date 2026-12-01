"""FastAPI application entrypoint for MEETPU AI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, detections, exports, georef, jobs, missions, uploads
from app.core.config import PROJECT_ROOT, get_settings
from app.core.logging import configure_logging
from app.core.security import SlidingWindowRateLimiter
from app.db.database import init_db
from app.services.vision import detect_compute_device


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    settings = get_settings()
    settings.resolved_secret_key()
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="MEETPU AI (மீட்பு AI)",
        description="AI-powered disaster assessment, UAV georeferencing, and emergency response platform.",
        version="0.3.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    rate_limiter = SlidingWindowRateLimiter(max_requests=settings.rate_limit_requests_per_min)

    @app.middleware("http")
    async def security_and_rate_limit_middleware(request: Request, call_next):
        client_host = request.client.host if request.client else "unknown"
        if not request.url.path.endswith("/health") and not rate_limiter.allow(client_host):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Rate limit exceeded. Retry shortly."},
            )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app.get("/api/v1/health", tags=["system"])
    def health() -> dict:
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": "0.3.0",
            "phases_implemented": [1, 2, 3],
            "compute_device": detect_compute_device(settings.vision_device),
            "vision_backend_config": settings.vision_backend,
            "llm_mode": settings.llm_mode,
        }

    app.include_router(auth.router)
    app.include_router(missions.router)
    app.include_router(uploads.router)
    app.include_router(jobs.router)
    app.include_router(detections.router)
    app.include_router(georef.router)
    app.include_router(exports.router)

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    if (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        def serve_spa_root() -> FileResponse:
            return FileResponse(frontend_dist / "index.html")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa_fallback(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = frontend_dist / Path(full_path).name
            if candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app


app = create_app()
