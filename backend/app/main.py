"""FastAPI application entrypoint for CreditPulse (Phase 5, Batch 2)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.auth import router as auth_router
from backend.app.api.customers import router as customers_router
from backend.app.api.health import router as health_router
from backend.app.api.users import router as users_router
from backend.app.core.config import Settings, get_settings
from backend.app.core.errors import register_error_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    cfg = settings or get_settings()

    # Automatic API documentation pages are disabled in production (SECURITY_AND_DATA_FLOW.md)
    app = FastAPI(
        title="CreditPulse API",
        version="0.3.0",
        docs_url=None if cfg.is_production else "/docs",
        redoc_url=None if cfg.is_production else "/redoc",
        openapi_url=None if cfg.is_production else "/openapi.json",
    )
    app.state.settings = cfg

    register_error_handlers(app)

    # In deployment, Caddy serves frontend and API on one origin (no CORS needed).
    # In local development, allow only the exact configured frontend origin, never '*'.
    if not cfg.is_production:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[cfg.cors_allowed_origin],
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    app.include_router(health_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(customers_router, prefix="/api/v1")
    return app


app = create_app()
