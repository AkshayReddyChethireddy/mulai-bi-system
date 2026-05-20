"""Pydantic schemas used across the application.

These serve three purposes:
  1. API request/response validation (FastAPI).
  2. Strict output schemas the LLM is forced to conform to (structured outputs).
  3. Inter-agent data contracts passed through LangGraph state.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ── Line-item extracted from a sales document ─────────────────────────────────

class SalesLineItem(BaseModel):
    """A single product row from an ingested sales report."""

    transaction_date: Optional[str] = Field(
        None,
        description="ISO-8601 date string (YYYY-MM-DD). Null if not determinable.",
    )
    item_name: str = Field(..., description="Product or service name.")
    quantity: Optional[int] = Field(None, description="Number of units sold.")
    unit_price: Optional[float] = Field(None, description="Price per unit.")
    total_cash: Optional[float] = Field(
        None, description="Total revenue for this line (quantity × unit_price)."
    )
    currency: str = Field(default="USD", description="Three-letter ISO currency code.")


class ExtractedReport(BaseModel):
    """Fully structured sales report returned by the Extractor Agent."""

    report_date: Optional[str] = Field(
        None, description="Overall report date if present at document level."
    )
    store_name: Optional[str] = Field(None, description="Merchant / store name.")
    line_items: list[SalesLineItem] = Field(
        default_factory=list, description="All line items found in the document."
    )
    total_revenue: Optional[float] = Field(
        None, description="Grand total revenue for the whole report."
    )
    notes: Optional[str] = Field(
        None, description="Any caveats or extraction ambiguities."
    )


# ── Supervisor routing ────────────────────────────────────────────────────────

class SupervisorDecision(BaseModel):
    """Structured output the Supervisor Agent must produce every step."""

    next: Literal["Extractor", "Analyst", "DatabaseAgent", "FINISH"] = Field(
        ...,
        description=(
            "Name of the next agent to invoke, or FINISH to end the workflow."
        ),
    )
    reasoning: str = Field(
        ..., description="One-sentence rationale for the routing decision."
    )


# ── Analytics ─────────────────────────────────────────────────────────────────

class DailySalesSummary(BaseModel):
    date: str
    total_revenue: float
    total_units: int


class AnalyticsReport(BaseModel):
    """Output produced by the Analyst Agent."""

    period_days: int
    daily_summaries: list[DailySalesSummary]
    total_revenue_period: float
    avg_daily_revenue: float
    revenue_trend: Literal["up", "down", "flat"]
    anomalies: list[str] = Field(
        default_factory=list,
        description="Human-readable descriptions of detected anomalies.",
    )
    inventory_warnings: list[str] = Field(
        default_factory=list,
        description="Items with critically low quantities.",
    )
    summary: str = Field(..., description="Narrative paragraph for executives.")


# ── API contracts ─────────────────────────────────────────────────────────────

class IngestResponse(BaseModel):
    report_id: str
    status: Literal["accepted", "completed", "failed"]
    message: str
    extracted_report: Optional[ExtractedReport] = None
    analytics: Optional[AnalyticsReport] = None


class HealthResponse(BaseModel):
    status: str = "ok"
    timestamp: datetime = Field(default_factory=datetime.utcnow)
