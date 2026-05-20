"""Analyst Agent — queries historical data and produces an AnalyticsReport."""

from __future__ import annotations

import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.graph.state import AgentState
from app.llm import get_llm
from app.models.schemas import AnalyticsReport
from app.tools.analytics_tools import (
    get_low_stock_items,
    get_revenue_anomalies,
    get_sales_last_n_days,
)

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a senior business intelligence analyst.

You have been given three data payloads from the database (daily sales, low-stock
items, and revenue anomalies) plus the newly ingested report context.

Your task is to produce a single JSON object that exactly matches this schema:

{
  "period_days": <int>,
  "daily_summaries": [{"date": "YYYY-MM-DD", "total_revenue": float, "total_units": int}],
  "total_revenue_period": <float>,
  "avg_daily_revenue": <float>,
  "revenue_trend": "<up|down|flat>",
  "anomalies": ["<human-readable description>"],
  "inventory_warnings": ["<human-readable description>"],
  "summary": "<one paragraph executive narrative>"
}

Rules:
- Output ONLY raw JSON. No markdown, no preamble.
- revenue_trend: compare last 7 days avg vs. prior 23 days avg. 'up' if >5% higher,
  'down' if >5% lower, else 'flat'.
- anomalies: turn each anomaly entry into a plain sentence, e.g.
  "2024-03-15 had unusually HIGH revenue of $4,200 (Z=2.8)."
- inventory_warnings: for each flagged item write e.g.
  "Widget A sold 42 units in 7 days — consider restocking."
- summary: one paragraph that a non-technical executive can understand.
"""


def analyst_node(state: AgentState) -> dict:
    """LangGraph node: pull historical data and produce AnalyticsReport."""
    llm = get_llm(temperature=0)

    # ── Gather raw data from the three analytics tools ────────────────────────
    daily_sales_json = get_sales_last_n_days.invoke({"days": 30})
    low_stock_json = get_low_stock_items.invoke({"quantity_threshold": 5})
    anomalies_json = get_revenue_anomalies.invoke({"z_score_threshold": 2.0})

    extracted = state.get("extracted_report")
    context_snippet = ""
    if extracted:
        context_snippet = (
            f"Newly ingested report: store={extracted.store_name}, "
            f"date={extracted.report_date}, "
            f"line_items={len(extracted.line_items)}, "
            f"total_revenue={extracted.total_revenue}"
        )

    user_content = (
        f"{context_snippet}\n\n"
        f"Daily sales (last 30 days):\n{daily_sales_json}\n\n"
        f"High-velocity items (last 7 days):\n{low_stock_json}\n\n"
        f"Revenue anomalies:\n{anomalies_json}"
    )

    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=user_content),
    ]

    response = llm.invoke(messages)

    try:
        raw = response.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()
        data = json.loads(raw)
        analytics = AnalyticsReport(**data)
        logger.info(
            "[Analyst] Produced analytics for report %s — trend=%s",
            state.get("report_id"),
            analytics.revenue_trend,
        )
        return {"analytics_report": analytics, "messages": [response]}
    except Exception as exc:
        logger.exception("[Analyst] Failed to parse analytics JSON: %s", exc)
        # Return a minimal placeholder so the graph can continue
        fallback = AnalyticsReport(
            period_days=30,
            daily_summaries=[],
            total_revenue_period=0.0,
            avg_daily_revenue=0.0,
            revenue_trend="flat",
            summary=f"Analytics generation failed: {exc}",
        )
        return {"analytics_report": fallback, "error": str(exc), "messages": [response]}
