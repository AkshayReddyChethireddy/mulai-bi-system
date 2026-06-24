"""FastAPI application entry point."""

from __future__ import annotations

import logging
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.api.v1.routes import router
from app.config import get_settings
from app.models.database import Base, engine

# ── Logging ───────────────────────────────────────────────────────────────────

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

# ── App factory ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="Mulai — Multi-Agent Business Intelligence API",
    description=(
        "Autonomous pipeline that ingests sales documents (text, PDF, images), "
        "extracts structured data, runs historical analytics, and persists results "
        "to PostgreSQL — all driven by a LangGraph multi-agent workflow."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "development" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

# Serve dashboard static assets
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/")
async def serve_dashboard() -> FileResponse:
    """Serve the single page application dashboard index.html."""
    return FileResponse("app/static/index.html")


# ── Startup / shutdown ────────────────────────────────────────────────────────

@app.on_event("startup")
async def _startup() -> None:
    logger.info("Creating database tables if they do not exist…")
    Base.metadata.create_all(bind=engine)
    logger.info("Mulai API started (env=%s, model=%s)", settings.app_env, settings.llm_model)


@app.on_event("shutdown")
async def _shutdown() -> None:
    logger.info("Mulai API shutting down.")
