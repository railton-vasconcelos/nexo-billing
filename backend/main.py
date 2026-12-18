"""Main FastAPI application for Nexo."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api import auth, charges, cycles, logs, receipts, residents, webhooks
from backend.api.ratelimit import SlidingWindow, client_ip
from backend.db.session import init_db
from config.settings import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    # Login e troca de senha têm limite próprio, bem mais baixo que o resto da API.
    # Webhooks (Evolution, na mesma máquina) e o health check ficam de fora.
    strict_paths = {"/api/auth/login", "/api/auth/credentials"}
    requests_per_ip = SlidingWindow(60)

    @app.middleware("http")
    async def rate_limit(request, call_next):
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/webhooks") and path != "/api/health":
            strict = path in strict_paths
            limit = settings.auth_rate_limit_per_minute if strict else settings.api_rate_limit_per_minute
            wait = requests_per_ip.hit(f"{'auth' if strict else 'api'}:{client_ip(request)}", limit)
            if wait is not None:
                return JSONResponse(
                    {"detail": "Muitas requisições. Tente de novo em instantes."},
                    status_code=429,
                    headers={"Retry-After": str(int(wait) + 1)},
                )
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(residents.router)
    app.include_router(cycles.router)
    app.include_router(charges.router)
    app.include_router(receipts.router)
    app.include_router(webhooks.router)
    app.include_router(logs.router)

    @app.get("/api/health", tags=["health"])
    def health():
        return {"status": "ok", "app": settings.app_name, "timezone": settings.app_timezone}

    if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Endpoint não encontrado.")
            target = FRONTEND_DIST / full_path
            if full_path and target.exists() and target.is_file():
                return FileResponse(target)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
