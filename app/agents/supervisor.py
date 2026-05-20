"""Supervisor Agent — evaluates graph state and routes to the next agent.

Uses structured outputs so the routing decision is always a valid
SupervisorDecision object, never free-form text.
"""

from __future__ import annotations

import logging
import time

from langchain_core.messages import HumanMessage, SystemMessage

from app.graph.state import AgentState
from app.llm import get_llm
from app.models.schemas import SupervisorDecision

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are the orchestration supervisor of a multi-agent
business intelligence pipeline. Your ONLY job is to inspect the current
workflow state and decide which specialist agent should run next.

Available agents:
  • Extractor      — parses raw_text into structured JSON (ExtractedReport).
  • Analyst        — queries historical DB data and produces an AnalyticsReport.
  • DatabaseAgent  — writes ExtractedReport + summary to PostgreSQL.
  • FINISH         — terminates the workflow.

Routing rules (apply in order):
  1. If raw_text is present but extracted_report is null → Extractor.
  2. If extracted_report is present but analytics_report is null → Analyst.
  3. If analytics_report is present but db_write_complete is false → DatabaseAgent.
  4. If db_write_complete is true → FINISH.
  5. If raw_text is empty/null → FINISH (nothing to process).

Always output a JSON object with exactly two fields:
  {"next": "<agent_name_or_FINISH>", "reasoning": "<one sentence>"}
"""


def supervisor_node(state: AgentState) -> dict:
    """LangGraph node: decide the next agent to run."""
    time.sleep(13)  # respect 5 RPM free-tier limit (60s / 5 = 12s between calls)
    llm = get_llm(temperature=0).with_structured_output(SupervisorDecision)

    # Build a concise state snapshot for the LLM
    snapshot = (
        f"raw_text present: {bool(state.get('raw_text'))}\n"
        f"extracted_report present: {state.get('extracted_report') is not None}\n"
        f"analytics_report present: {state.get('analytics_report') is not None}\n"
        f"db_write_complete: {state.get('db_write_complete', False)}\n"
        f"error: {state.get('error') or 'none'}"
    )

    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=f"Current state:\n{snapshot}"),
    ]

    decision: SupervisorDecision = llm.invoke(messages)
    logger.info(
        "[Supervisor] → %s | reason: %s",
        decision.next,
        decision.reasoning,
    )

    return {"next_agent": decision.next}
