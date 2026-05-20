"""API v1 routes.

Endpoints
─────────
POST /api/v1/ingest   — Accept a file upload, run the multi-agent pipeline,
                         and return a fully populated IngestResponse.
GET  /api/v1/health   — Liveness check.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Security, UploadFile
from fastapi.security.api_key import APIKeyHeader

from app.config import get_settings
from app.graph.workflow import compiled_graph
from app.models.database import IngestionRun, SessionLocal
from app.models.schemas import HealthResponse, IngestResponse
from app.services.ingestion import extract_text_from_upload

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

# ── API-key security ──────────────────────────────────────────────────────────

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=True)


def _verify_api_key(api_key: str = Security(_api_key_header)) -> str:
    settings = get_settings()
    if api_key != settings.api_key:
        raise HTTPException(status_code=403, detail="Invalid API key.")
    return api_key


# ── /health ───────────────────────────────────────────────────────────────────

@router.get("/health", response_model=HealthResponse, tags=["ops"])
async def health() -> HealthResponse:
    """Liveness probe — no auth required."""
    return HealthResponse(status="ok", timestamp=datetime.now(timezone.utc))


# ── /ingest ───────────────────────────────────────────────────────────────────

@router.post(
    "/ingest",
    response_model=IngestResponse,
    tags=["pipeline"],
    summary="Ingest a sales document and run the BI pipeline",
    description=(
        "Upload a .txt, .pdf, or image file containing a sales report. "
        "The multi-agent pipeline will OCR, extract, analyse, and persist the data "
        "then return a structured JSON response with the full results."
    ),
)
async def ingest_document(
    file: UploadFile,
    _: str = Depends(_verify_api_key),
) -> IngestResponse:
    # ── 1. Extract raw text from the uploaded file ────────────────────────────
    report_id, raw_text = await extract_text_from_upload(file)

    # ── 2. Create an audit record in the DB ───────────────────────────────────
    db = SessionLocal()
    try:
        run = IngestionRun(
            report_id=report_id,
            filename=file.filename,
            raw_text=raw_text[:10_000],  # cap stored text to avoid huge blobs
            status="pending",
        )
        db.add(run)
        db.commit()
    except Exception as exc:
        logger.exception("Failed to create IngestionRun for %s", report_id)
        db.rollback()
    finally:
        db.close()

    # ── 3. Run the LangGraph pipeline ─────────────────────────────────────────
    initial_state = {
        "messages": [],
        "report_id": report_id,
        "filename": file.filename,
        "raw_text": raw_text,
        "extracted_report": None,
        "analytics_report": None,
        "next_agent": None,
        "db_write_complete": False,
        "error": None,
    }

    try:
        final_state = compiled_graph.invoke(initial_state)
    except Exception as exc:
        logger.exception("LangGraph pipeline failed for report %s", report_id)
        return IngestResponse(
            report_id=report_id,
            status="failed",
            message=f"Pipeline error: {exc}",
        )

    # ── 4. Build response ─────────────────────────────────────────────────────
    error = final_state.get("error")
    db_ok = final_state.get("db_write_complete", False)

    return IngestResponse(
        report_id=report_id,
        status="completed" if db_ok else "failed",
        message=(
            "Pipeline completed successfully."
            if db_ok
            else f"Pipeline finished with errors: {error}"
        ),
        extracted_report=final_state.get("extracted_report"),
        analytics=final_state.get("analytics_report"),
    )
