"""Database Agent — persists the ExtractedReport and updates run status."""

from __future__ import annotations

import logging

from langchain_core.messages import SystemMessage

from app.graph.state import AgentState
from app.tools.db_tools import insert_sales_records, update_ingestion_run_status

logger = logging.getLogger(__name__)


def database_agent_node(state: AgentState) -> dict:
    """LangGraph node: write extracted data and analytics summary to PostgreSQL.

    This agent does NOT use an LLM — it directly calls the typed tools because
    the data contract (ExtractedReport → SalesRecord rows) is deterministic.
    Using an LLM here would add latency and token cost with no accuracy benefit.
    """
    report_id = state.get("report_id", "unknown")
    extracted = state.get("extracted_report")
    analytics = state.get("analytics_report")

    if extracted is None:
        msg = f"[DatabaseAgent] No extracted_report in state for {report_id}. Skipping insert."
        logger.warning(msg)
        return {
            "db_write_complete": False,
            "error": msg,
            "messages": [SystemMessage(content=msg)],
        }

    # ── Insert line items ─────────────────────────────────────────────────────
    insert_result = insert_sales_records.invoke(
        {
            "report_id": report_id,
            "extracted_report_json": extracted.model_dump_json(),
        }
    )
    logger.info("[DatabaseAgent] insert_sales_records → %s", insert_result)

    # ── Update run status ─────────────────────────────────────────────────────
    summary = analytics.summary if analytics else ""
    error_msg = state.get("error") or ""
    final_status = "failed" if insert_result.startswith("ERROR") else "success"

    status_result = update_ingestion_run_status.invoke(
        {
            "report_id": report_id,
            "status": final_status,
            "analyst_summary": summary,
            "error_message": error_msg if final_status == "failed" else "",
        }
    )
    logger.info("[DatabaseAgent] update_ingestion_run_status → %s", status_result)

    combined_message = f"{insert_result} | {status_result}"
    return {
        "db_write_complete": final_status == "success",
        "messages": [SystemMessage(content=combined_message)],
    }
