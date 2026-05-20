"""Analytics query tools exposed to LangGraph agents.

These tools query historical PostgreSQL data so the Analyst Agent can
detect trends, anomalies, and inventory shortages.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone

from langchain_core.tools import tool
from sqlalchemy import func, text

from app.models.database import SalesRecord, SessionLocal

logger = logging.getLogger(__name__)


@tool
def get_sales_last_n_days(days: int = 30) -> str:
    """Retrieve daily sales aggregates for the past N days from the database.

    Arguments:
    - days: number of calendar days to look back (default 30, max 365).

    Returns a JSON string with a list of objects, each containing:
      { "date": "YYYY-MM-DD", "total_revenue": float, "total_units": int }

    If no records exist for a day it is omitted from the result.
    Returns an error string prefixed with 'ERROR:' on failure.
    """
    days = min(max(days, 1), 365)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()

    db = SessionLocal()
    try:
        rows = (
            db.query(
                SalesRecord.transaction_date,
                func.sum(SalesRecord.total_cash).label("total_revenue"),
                func.sum(SalesRecord.quantity).label("total_units"),
            )
            .filter(SalesRecord.transaction_date >= cutoff.isoformat())
            .group_by(SalesRecord.transaction_date)
            .order_by(SalesRecord.transaction_date)
            .all()
        )

        result = [
            {
                "date": str(row.transaction_date),
                "total_revenue": float(row.total_revenue or 0),
                "total_units": int(row.total_units or 0),
            }
            for row in rows
        ]
        return json.dumps(result)

    except Exception as exc:
        logger.exception("Analytics query failed")
        return f"ERROR: {exc}"
    finally:
        db.close()


@tool
def get_low_stock_items(quantity_threshold: int = 5) -> str:
    """Identify items whose total sold quantity over the last 7 days exceeds threshold.

    Use this to flag high-velocity items that may need restocking soon.

    Arguments:
    - quantity_threshold: items with total units sold above this value in the
      last 7 days are flagged as high-demand / potential stock risk.

    Returns a JSON array of { "item_name": str, "total_units_sold": int }.
    Returns an error string prefixed with 'ERROR:' on failure.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).date()

    db = SessionLocal()
    try:
        rows = (
            db.query(
                SalesRecord.item_name,
                func.sum(SalesRecord.quantity).label("total_units"),
            )
            .filter(SalesRecord.transaction_date >= cutoff.isoformat())
            .group_by(SalesRecord.item_name)
            .having(func.sum(SalesRecord.quantity) >= quantity_threshold)
            .order_by(func.sum(SalesRecord.quantity).desc())
            .all()
        )

        result = [
            {"item_name": row.item_name, "total_units_sold": int(row.total_units or 0)}
            for row in rows
        ]
        return json.dumps(result)

    except Exception as exc:
        logger.exception("Low-stock query failed")
        return f"ERROR: {exc}"
    finally:
        db.close()


@tool
def get_revenue_anomalies(z_score_threshold: float = 2.0) -> str:
    """Detect days whose revenue deviates significantly from the 30-day mean.

    Uses a simple Z-score calculation (no external ML library required).

    Arguments:
    - z_score_threshold: days with |z| >= this value are flagged as anomalies
      (default 2.0 ≈ top/bottom ~2.5% of a normal distribution).

    Returns a JSON array of:
      { "date": str, "revenue": float, "z_score": float, "direction": "high"|"low" }
    Returns an error string prefixed with 'ERROR:' on failure.
    """
    db = SessionLocal()
    try:
        rows = (
            db.query(
                SalesRecord.transaction_date,
                func.sum(SalesRecord.total_cash).label("revenue"),
            )
            .group_by(SalesRecord.transaction_date)
            .order_by(SalesRecord.transaction_date)
            .all()
        )

        if not rows:
            return json.dumps([])

        revenues = [float(r.revenue or 0) for r in rows]
        mean = sum(revenues) / len(revenues)
        variance = sum((r - mean) ** 2 for r in revenues) / len(revenues)
        std = variance ** 0.5 or 1.0  # avoid zero-division on flat data

        anomalies = []
        for row, rev in zip(rows, revenues):
            z = (rev - mean) / std
            if abs(z) >= z_score_threshold:
                anomalies.append(
                    {
                        "date": str(row.transaction_date),
                        "revenue": rev,
                        "z_score": round(z, 3),
                        "direction": "high" if z > 0 else "low",
                    }
                )

        return json.dumps(anomalies)

    except Exception as exc:
        logger.exception("Anomaly detection failed")
        return f"ERROR: {exc}"
    finally:
        db.close()
