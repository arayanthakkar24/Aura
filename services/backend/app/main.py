"""FastAPI application factory scaffold (not launched yet)."""

from __future__ import annotations

from fastapi import FastAPI

from app.api.schemas import HealthResponse


def create_app() -> FastAPI:
    """Create the Aura loopback FastAPI app with docs disabled by default."""
    app = FastAPI(
        title="Aura Local Backend",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok")

    return app


app = create_app()
