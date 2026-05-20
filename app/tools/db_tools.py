"""Database interaction tools exposed to LangGraph agents.

Each function is decorated with @tool so the LLM can discover and call it.
The docstring is the *only* description the LLM sees — keep it precise.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.tools import tool
from sqlalchemy.orm import Session

from app.models.database import IngestionRun, SalesRecord, SessionLocal
from app.models.schemas import ExtractedReport, SalesLineItem

logger = logging.getLogger(__name__)


def _get_db() -> Session:
    return SessionLocal()


@tool
def insert_sales_records(report_id: str, extracted_report_json: str) -> str:
    """Insert structured sales line-items into the PostgreSQL database.

    Call this tool ONLY after the ExtractedReport JSON has been validated by
    the Extractor Agent.  The tool expects two arguments:

    - report_id: the UUID string that identifies the current ingestion run.
    - extracted_report_json: a JSON string that conforms to the ExtractedReport
      schema (fields: report_date, store_name, line_items, total_revenue, notes).

    Returns a confirmation string with the number of rows inserted, or an error
    message prefixed with 'ERROR:' if the operation fails.
    """
    db = _get_db()
    try:
        data = json.loads(extracted_report_json)
        report = ExtractedReport(**data)

        rows_inserted = 0
        for item in report.line_items:
            record = SalesRecord(
                report_id=report_id,
                transaction_date=item.transaction_date,
                item_name=item.item_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                total_cash=item.total_cash,
                currency=item.currency,
            )
            db.add(record)
            rows_inserted += 1

        db.commit()
        logger.info("Inserted %d sales records for report %s", rows_inserted, report_id)
        return f"SUCCESS: inserted {rows_inserted} sales record(s) for report_id={report_id}."

    except Exception as exc:
        db.rollback()
        logger.exception("Failed to insert sales records for report %s", report_id)
        return f"ERROR: {exc}"
    finally:
        db.close()


@tool
def update_ingestion_run_status(
    report_id: str,
    status: str,
    analyst_summary: str = "",
    error_message: str = "",
) -> str:
    """Update the status of an IngestionRun row in the database.

    Arguments:
    - report_id: UUID of the ingestion run to update.
    - status: one of 'pending', 'success', or 'failed'.
    - analyst_summary: optional narrative summary produced by the Analyst Agent.
    - error_message: optional error detail when status is 'failed'.

    Returns a confirmation string or an error prefixed with 'ERROR:'.
    """
    db = _get_db()
    try:
        run = db.query(IngestionRun).filter(IngestionRun.report_id == report_id).first()
        if run is None:
            return f"ERROR: no IngestionRun found with report_id={report_id}."

        run.status = status
        if analyst_summary:
            run.analyst_summary = analyst_summary
        if error_message:
            run.error_message = error_message

        db.commit()
        return f"SUCCESS: IngestionRun {report_id} updated to status='{status}'."
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to update IngestionRun %s", report_id)
        return f"ERROR: {exc}"
    finally:
        db.close()
