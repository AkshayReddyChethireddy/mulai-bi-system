"""LangGraph shared state definition.

Every node in the graph reads from and writes to this typed dict.
LangGraph merges node outputs back into this state automatically.
"""

from __future__ import annotations

from typing import Annotated, Any, Optional

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from app.models.schemas import AnalyticsReport, ExtractedReport


class AgentState(TypedDict):
    # ── Conversation history (auto-appended via add_messages reducer) ──────────
    messages: Annotated[list[BaseMessage], add_messages]

    # ── Ingest metadata ────────────────────────────────────────────────────────
    report_id: str                       # UUID for the current run
    filename: Optional[str]              # original upload filename

    # ── Raw content produced by the ingestion service / vision OCR ────────────
    raw_text: Optional[str]              # plain-text / markdown extracted from doc

    # ── Structured data produced by the Extractor Agent ───────────────────────
    extracted_report: Optional[ExtractedReport]

    # ── Analytics produced by the Analyst Agent ───────────────────────────────
    analytics_report: Optional[AnalyticsReport]

    # ── Routing & control ─────────────────────────────────────────────────────
    next_agent: Optional[str]            # set by Supervisor to direct the graph
    db_write_complete: bool              # flipped to True after DB insert succeeds
    error: Optional[str]                 # non-fatal error message for logging
