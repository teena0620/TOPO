"""TOPO FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.database import SessionLocal, init_db
from app.providers.registry import build_default_registry
from app.seed.locations_seed import seed_locations
from app.seed.mmr_seed import seed_database

logger = logging.getLogger("topo")
STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.app_env.lower() == "production" and not settings.jwt_secret_key.strip():
        logger.warning(
            "JWT_SECRET_KEY is not set in production! Sessions will invalidate on restart or across workers."
        )
    init_db()
    with SessionLocal() as db:
        seed_database(db)
        seed_locations(db)
    app.state.provider_registry = build_default_registry()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description=(
            "Multi-modal transportation comparison platform exclusively designed for the "
            "Mumbai Metropolitan Region (MMR). All costs in INR. Strict provenance: "
            "never fabricates train schedules, fares, operational metro lines, or live traffic."
        ),
        version=__version__,
        lifespan=lifespan,
    )

    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=("*" not in origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        return Response(status_code=204)

    @app.get("/", include_in_schema=False)
    def serve_frontend():
        index_path = STATIC_DIR / "index.html"
        if index_path.exists():
            return FileResponse(str(index_path))
        return {
            "app": settings.app_name,
            "version": __version__,
            "docs": "/docs",
            "api": settings.api_v1_prefix,
        }

    return app


app = create_app()
