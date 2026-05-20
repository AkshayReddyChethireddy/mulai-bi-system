"""Extractor Agent — parses raw text into a validated ExtractedReport."""

from __future__ import annotations

import json
import logging

from langchain_core.messages import HumanMessage, SystemMessage

from app.graph.state import AgentState
from app.llm import get_llm
from app.models.schemas import ExtractedReport

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a precise data extraction engine.

Your ONLY job is to read the raw sales document text provided by the user and
convert it into a single, well-formed JSON object that exactly matches the
ExtractedReport schema:

{
  "report_date": "<YYYY-MM-DD or null>",
  "store_name": "<string or null>",
  "line_items": [
    {
      "transaction_date": "<YYYY-MM-DD or null>",
      "item_name": "<string>",
      "quantity": <integer or null>,
      "unit_price": <float or null>,
      "total_cash": <float or null>,
      "currency": "<ISO-4217 code, default USD>"
    }
  ],
  "total_revenue": <float or null>,
  "notes": "<any caveats about extraction quality or null>"
}

Rules:
- Output ONLY the raw JSON. No markdown fences, no explanation, no preamble.
- Every monetary value must be a plain float (no currency symbols).
- If a field cannot be determined from the text, use null.
- If no line items are found, return an empty list for line_items.
"""


def extractor_node(state: AgentState) -> dict:
    """LangGraph node: extract structured data from raw_text."""
    llm = get_llm(temperature=0)

    raw_text = state.get("raw_text") or ""
    if not raw_text.strip():
        logger.warning("[Extractor] raw_text is empty — returning empty report.")
        return {
            "extracted_report": ExtractedReport(line_items=[]),
            "messages": [SystemMessage(content="[Extractor] raw_text was empty.")],
        }

    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=f"Raw sales document:\n\n{raw_text}"),
    ]

    response = llm.invoke(messages)
    raw_json = response.content.strip()
    # Strip markdown code fences if the model adds them despite instructions
    if raw_json.startswith("```"):
        raw_json = raw_json.split("```")[1]
        if raw_json.startswith("json"):
            raw_json = raw_json[4:]
        raw_json = raw_json.strip()

    try:
        data = json.loads(raw_json)
        extracted = ExtractedReport(**data)
        logger.info(
            "[Extractor] Parsed %d line items for report %s",
            len(extracted.line_items),
            state.get("report_id"),
        )
        return {
            "extracted_report": extracted,
            "messages": [response],
        }
    except Exception as exc:
        logger.exception("[Extractor] JSON parse failed: %s", exc)
        return {
            "extracted_report": ExtractedReport(line_items=[], notes=f"Parse error: {exc}"),
            "error": str(exc),
            "messages": [response],
        }
