"""LangGraph workflow definition.

Topology
────────
        ┌──────────────┐
  START → │  supervisor  │ ──────────────────────────┐
        └──────┬───────┘                            │ FINISH
               │ (next_agent)                       ▼
          ┌────▼──────────────────┐            [ END ]
          │  conditional_router   │
          └────┬──────────────────┘
               │
    ┌──────────┼──────────┬──────────────┐
    ▼          ▼          ▼              ▼
 Extractor  Analyst  DatabaseAgent  (FINISH→END)
    │          │          │
    └──────────┴──────────┴──→ supervisor (loop)
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agents.analyst import analyst_node
from app.agents.database_agent import database_agent_node
from app.agents.extractor import extractor_node
from app.agents.supervisor import supervisor_node
from app.graph.state import AgentState

# ── Node names (constants avoid typos) ────────────────────────────────────────
SUPERVISOR = "supervisor"
EXTRACTOR = "Extractor"
ANALYST = "Analyst"
DATABASE_AGENT = "DatabaseAgent"


def _route(state: AgentState) -> str:
    """Conditional edge: read next_agent set by the supervisor node."""
    next_agent = state.get("next_agent", "FINISH")
    if next_agent == "FINISH":
        return END
    return next_agent


def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)

    # ── Register nodes ─────────────────────────────────────────────────────────
    graph.add_node(SUPERVISOR, supervisor_node)
    graph.add_node(EXTRACTOR, extractor_node)
    graph.add_node(ANALYST, analyst_node)
    graph.add_node(DATABASE_AGENT, database_agent_node)

    # ── Entry point ────────────────────────────────────────────────────────────
    graph.add_edge(START, SUPERVISOR)

    # ── Supervisor → conditional fan-out ───────────────────────────────────────
    graph.add_conditional_edges(
        SUPERVISOR,
        _route,
        {
            EXTRACTOR: EXTRACTOR,
            ANALYST: ANALYST,
            DATABASE_AGENT: DATABASE_AGENT,
            END: END,
        },
    )

    # ── Each specialist loops back to the supervisor ───────────────────────────
    graph.add_edge(EXTRACTOR, SUPERVISOR)
    graph.add_edge(ANALYST, SUPERVISOR)
    graph.add_edge(DATABASE_AGENT, SUPERVISOR)

    return graph


# Compile once at import time — reused across all requests
compiled_graph = build_graph().compile()
