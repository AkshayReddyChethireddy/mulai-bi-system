"""End-to-end streaming test for the Mulai multi-agent pipeline.

Run from the project root:
    python test_engine.py

Streams every node transition so you can watch the Supervisor route,
each agent execute, and the DB write confirm — all in real time.
"""

import asyncio
import uuid
import json
from app.graph.workflow import compiled_graph
from app.models.database import IngestionRun, SessionLocal


def _truncate(text: str, limit: int = 200) -> str:
    return text[:limit] + "..." if len(text) > limit else text


async def run_end_to_end_test():
    with open("sample_report.txt", "r") as f:
        raw_report = f.read()

    report_id = uuid.uuid4().hex

    # Pre-create the IngestionRun so the FK constraint in sales_records is satisfied
    db = SessionLocal()
    try:
        db.add(IngestionRun(report_id=report_id, filename="sample_report.txt",
                            raw_text=raw_report[:10_000], status="pending"))
        db.commit()
    finally:
        db.close()

    initial_state = {
        "messages": [],
        "report_id": report_id,
        "filename": "sample_report.txt",
        "raw_text": raw_report,
        "extracted_report": None,
        "analytics_report": None,
        "next_agent": None,
        "db_write_complete": False,
        "error": None,
    }

    print("Starting Multi-Agent End-to-End Test...\n")
    print(f"Report ID : {report_id}")
    print(f"Input     :\n{raw_report}")
    print("=" * 70)

    node_order = []

    async for event in compiled_graph.astream(initial_state, stream_mode="updates"):
        for node_name, state_update in event.items():
            node_order.append(node_name)
            print(f"\n NODE EXECUTED: [{node_name.upper()}]")

            # Supervisor routing decision
            if "next_agent" in state_update:
                print(f"  Supervisor routed to -> {state_update['next_agent']}")

            # Last agent message
            if state_update.get("messages"):
                last = state_update["messages"][-1]
                content = getattr(last, "content", str(last))
                print(f"  Last message  : {_truncate(content)}")

            # Extractor output
            if state_update.get("extracted_report"):
                er = state_update["extracted_report"]
                print(f"  Store         : {er.store_name}")
                print(f"  Report date   : {er.report_date}")
                print(f"  Line items    : {len(er.line_items)}")
                print(f"  Total revenue : {er.total_revenue}")
                for item in er.line_items:
                    print(f"    - {item.item_name}: qty={item.quantity} @ ${item.unit_price} = ${item.total_cash}")

            # Analyst output
            if state_update.get("analytics_report"):
                ar = state_update["analytics_report"]
                print(f"  Trend         : {ar.revenue_trend}")
                print(f"  Period revenue: ${ar.total_revenue_period}")
                print(f"  Anomalies     : {ar.anomalies}")
                print(f"  Inv. warnings : {ar.inventory_warnings}")
                print(f"  Summary       : {_truncate(ar.summary)}")

            # DB write result
            if "db_write_complete" in state_update:
                status = "SUCCESS" if state_update["db_write_complete"] else "PENDING/FAILED"
                print(f"  DB write      : {status}")

            if state_update.get("error"):
                print(f"  ERROR         : {state_update['error']}")

            print("-" * 70)

    print("\n" + "=" * 70)
    print("PIPELINE COMPLETE")
    print(f"  Node execution order : {' -> '.join(node_order)}")

    # ── Checklist ─────────────────────────────────────────────────────────────
    print("\nCHECKLIST")
    checks = {
        "Supervisor routed to Extractor first": node_order[1] == "Extractor" if len(node_order) > 1 else False,
        "Extractor ran"                        : "Extractor" in node_order,
        "Analyst ran"                          : "Analyst" in node_order,
        "DatabaseAgent ran"                    : "DatabaseAgent" in node_order,
        "Pipeline terminated with FINISH"      : node_order[-1] == "supervisor",
    }
    for label, passed in checks.items():
        icon = "PASS" if passed else "FAIL"
        print(f"  [{icon}] {label}")


if __name__ == "__main__":
    asyncio.run(run_end_to_end_test())
