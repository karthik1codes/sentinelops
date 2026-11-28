"""SentinelOps FastAPI application entry point.

Start with:  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
Tables are created by Alembic migrations, never here.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend import __version__
from backend.api.routes import agents, health, integrations, investigations, remediations, stream
from backend.core.config import get_settings
from backend.core.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from backend.core.logging import configure_logging, get_logger

logger = get_logger("sentinelops.main")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    settings = get_settings()
    if not settings.api_key_roles:
        logger.warning("No API keys configured — authenticated endpoints will fail closed.")
    logger.info("SentinelOps started", extra={"version": __version__, "environment": settings.app_env})
    yield
    logger.info("SentinelOps stopped")


app = FastAPI(
    title="SentinelOps",
    description="Secure autonomous SRE investigation platform. All MCP traffic passes through AgntID.",
    version=__version__,
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

app.include_router(health.router)
app.include_router(integrations.router)
app.include_router(agents.router)
app.include_router(investigations.router)
app.include_router(stream.router)
app.include_router(remediations.router)
