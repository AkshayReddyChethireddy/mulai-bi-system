"""API v1 routes.

Endpoints
─────────
POST /api/v1/auth/login     — Authenticate user, set secure session cookie.
POST /api/v1/auth/logout    — Clear session cookie.
POST /api/v1/ingest         — Start ingestion run in background and return report_id.
GET  /api/v1/ingest/stream  — Stream real-time agent execution updates via SSE.
GET  /api/v1/history        — Retrieve past ingestion runs history.
GET  /api/v1/history/{id}   — Retrieve details of a specific ingestion run.
GET  /api/v1/stats          — Retrieve system-wide analytics stats.
GET  /api/v1/health         — Liveness check.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Dict

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Security,
    UploadFile,
    Request,
    Response,
    BackgroundTasks,
)
from fastapi.responses import StreamingResponse
from fastapi.security.api_key import APIKeyHeader
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.graph.workflow import compiled_graph
from app.models.database import IngestionRun, SalesRecord, SessionLocal, get_db
from app.models.schemas import (
    HealthResponse,
    IngestResponse,
    LoginRequest,
    IngestionRunSummary,
    IngestionRunDetail,
    DashboardStatsResponse,
)
from app.services.ingestion import extract_text_from_upload

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")

# Global maps for streaming concurrency management
active_streams: Dict[str, asyncio.Queue] = {}
active_tasks: Dict[str, asyncio.Task] = {}

# ── API-key / Session security ────────────────────────────────────────────────

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_auth(
    request: Request,
    api_key_header: str = Security(_api_key_header),
) -> str:
    """Authentication dependency supporting both headers and HTTP-only session cookies."""
    settings = get_settings()
    
    # 1. API Clients (headers)
    if api_key_header and api_key_header == settings.api_key:
        return api_key_header
        
    # 2. Web UI Clients (secure HTTP-only cookie)
    session_cookie = request.cookies.get("session_token")
    if session_cookie and session_cookie == settings.api_key:
        return session_cookie
        
    raise HTTPException(
        status_code=401,
        detail="Authentication credentials missing or invalid.",
    )


# ── Auth Endpoints ────────────────────────────────────────────────────────────

@router.post("/auth/login", tags=["auth"])
async def login(payload: LoginRequest, response: Response):
    """Authenticate and set secure HTTP-only cookie."""
    settings = get_settings()
    if payload.api_key != settings.api_key:
        raise HTTPException(status_code=403, detail="Invalid API key passcode.")
    
    response.set_cookie(
        key="session_token",
        value=settings.api_key,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        max_age=86400 * 7,  # 7 days
    )
    return {"status": "ok", "message": "Successfully logged in."}


@router.post("/auth/logout", tags=["auth"])
async def logout(response: Response):
    """Clear session cookie."""
    response.delete_cookie(key="session_token")
    return {"status": "ok", "message": "Successfully logged out."}


# ── /health ───────────────────────────────────────────────────────────────────

@router.get("/health", response_model=HealthResponse, tags=["ops"])
async def health() -> HealthResponse:
    """Liveness probe — no auth required."""
    return HealthResponse(status="ok", timestamp=datetime.now(timezone.utc))


# ── /ingest & streaming worker ─────────────────────────────────────────────────

async def run_graph_pipeline_task(report_id: str, initial_state: dict):
    """Asynchronous background worker running the LangGraph state stream."""
    queue = active_streams.get(report_id)
    state = initial_state.copy()
    
    try:
        if queue:
            await queue.put({
                "type": "progress",
                "node": "Ingestion",
                "message": "Raw file ingested. Initializing multi-agent graph...",
            })
            
        async for event in compiled_graph.astream(initial_state, stream_mode="updates"):
            if not queue:
                break
                
            for node_name, node_output in event.items():
                # Merge updates to construct local snapshot of final state
                for k, v in node_output.items():
                    if k == "messages":
                        state["messages"].extend(v)
                    else:
                        state[k] = v
                
                # Stream human-friendly updates to the active client
                msg = f"Agent '{node_name}' completed execution step."
                data = {
                    "type": "progress",
                    "node": node_name,
                    "message": msg,
                }
                
                if node_name == "Extractor" and "extracted_report" in node_output:
                    rep = node_output["extracted_report"]
                    if rep:
                        data["details"] = f"Extracted {len(rep.line_items)} line items."
                elif node_name == "Analyst" and "analytics_report" in node_output:
                    an = node_output["analytics_report"]
                    if an:
                        data["details"] = f"Trend: {an.revenue_trend.upper()}. Anomalies: {len(an.anomalies)}."
                elif node_name == "DatabaseAgent":
                    db_ok = node_output.get("db_write_complete", False)
                    data["details"] = "Database write completed and committed successfully." if db_ok else "Database write failed."
                
                await queue.put(data)
                
        # Final evaluation
        db_ok = state.get("db_write_complete", False)
        error = state.get("error")
        
        if db_ok:
            if queue:
                extracted = state.get("extracted_report")
                analytics = state.get("analytics_report")
                await queue.put({
                    "type": "completed",
                    "node": "FINISH",
                    "message": "BI pipeline completed successfully.",
                    "data": {
                        "extracted_report": extracted.model_dump() if extracted else None,
                        "analytics": analytics.model_dump() if analytics else None,
                    }
                })
        else:
            if queue:
                await queue.put({
                    "type": "error",
                    "node": "FINISH",
                    "message": f"BI pipeline finished with errors: {error or 'Database write incomplete.'}"
                })
                
    except Exception as exc:
        logger.exception("LangGraph background task failed for %s", report_id)
        if queue:
            await queue.put({
                "type": "error",
                "node": "SYSTEM",
                "message": f"Pipeline failed internally: {exc}"
            })
    finally:
        if queue:
            await queue.put(None)  # Sentinel to close generator loop
        active_tasks.pop(report_id, None)


@router.post(
    "/ingest",
    response_model=IngestResponse,
    tags=["pipeline"],
    summary="Ingest a sales document and run the BI pipeline",
)
async def ingest_document(
    file: UploadFile,
    background_tasks: BackgroundTasks,
    _: str = Depends(verify_auth),
) -> IngestResponse:
    """Ingest upload, register stream queue, and start async graph pipeline."""
    # 1. Extract raw text from file
    report_id, raw_text = await extract_text_from_upload(file)

    # Initialize streaming queue
    active_streams[report_id] = asyncio.Queue()

    # 2. Save initial audit record
    db = SessionLocal()
    try:
        run = IngestionRun(
            report_id=report_id,
            filename=file.filename,
            raw_text=raw_text[:10_000],
            status="pending",
        )
        db.add(run)
        db.commit()
    except Exception:
        logger.exception("Failed to save IngestionRun for %s", report_id)
        db.rollback()
    finally:
        db.close()

    # 3. Trigger LangGraph task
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
    
    background_tasks.add_task(run_graph_pipeline_task, report_id, initial_state)

    return IngestResponse(
        report_id=report_id,
        status="accepted",
        message="Pipeline accepted upload. Listen to Server-Sent Events to stream progress.",
    )


@router.get("/ingest/stream/{report_id}", tags=["pipeline"])
async def stream_ingest(
    report_id: str,
    request: Request,
    _: str = Depends(verify_auth),
):
    """Server-Sent Events endpoint streaming the multi-agent graph progression."""
    if report_id not in active_streams:
        raise HTTPException(status_code=404, detail="Active streaming session not found.")
        
    queue = active_streams[report_id]
    
    async def event_generator():
        try:
            while True:
                # Check for client disconnect
                if await request.is_disconnected():
                    logger.info("Client disconnected from stream %s", report_id)
                    break
                    
                try:
                    # Non-blocking fetch with heartbeat timeout check
                    msg = await asyncio.wait_for(queue.get(), timeout=2.0)
                except asyncio.TimeoutError:
                    yield "event: ping\ndata: heartbeat\n\n"
                    continue
                    
                if msg is None:
                    break  # Sentinel reached
                    
                yield f"event: {msg['type']}\ndata: {json.dumps(msg)}\n\n"
                
        except asyncio.CancelledError:
            logger.info("Stream cancelled for %s", report_id)
        finally:
            active_streams.pop(report_id, None)
            logger.info("Cleaned up streaming resources for %s", report_id)
            
    return StreamingResponse(event_generator(), media_type="text/event-stream")


# ── History & Stats Query Endpoints ───────────────────────────────────────────

@router.get("/history", response_model=list[IngestionRunSummary], tags=["history"])
async def get_history(
    limit: int = 30,
    db: Session = Depends(get_db),
    _: str = Depends(verify_auth),
):
    """List recent ingestion runs (most recent first)."""
    runs = (
        db.query(IngestionRun)
        .order_by(IngestionRun.created_at.desc())
        .limit(limit)
        .all()
    )
    return runs


@router.get("/history/{report_id}", response_model=IngestionRunDetail, tags=["history"])
async def get_run_details(
    report_id: str,
    db: Session = Depends(get_db),
    _: str = Depends(verify_auth),
):
    """Get complete logs, analyst summary, and sales records of a specific run."""
    run = db.query(IngestionRun).filter(IngestionRun.report_id == report_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Ingestion run not found.")
        
    sales = db.query(SalesRecord).filter(SalesRecord.report_id == report_id).all()
    
    # Construct response manually to ensure compatibility with pydantic schemas
    return IngestionRunDetail(
        report_id=run.report_id,
        filename=run.filename,
        raw_text=run.raw_text,
        status=run.status,
        error_message=run.error_message,
        analyst_summary=run.analyst_summary,
        created_at=run.created_at,
        sales_records=sales,
    )


@router.get("/stats", response_model=DashboardStatsResponse, tags=["history"])
async def get_stats(
    db: Session = Depends(get_db),
    _: str = Depends(verify_auth),
):
    """Retrieve aggregated dashboard metrics (revenue, success count, rate)."""
    # 1. Total revenue processed
    revenue_sum = db.query(func.sum(SalesRecord.total_cash)).scalar() or 0.0
    
    # 2. Ingestion counts
    total_runs = db.query(func.count(IngestionRun.id)).scalar() or 0
    total_items = db.query(func.count(SalesRecord.id)).scalar() or 0
    
    # 3. Success rate
    success_runs = (
        db.query(func.count(IngestionRun.id))
        .filter(IngestionRun.status == "success")
        .scalar()
        or 0
    )
    success_rate = (success_runs / total_runs * 100.0) if total_runs > 0 else 0.0
    
    return DashboardStatsResponse(
        total_revenue=float(revenue_sum),
        total_reports=total_runs,
        total_sales_items=total_items,
        success_rate=float(success_rate),
    )

