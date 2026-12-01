# Mulai BI

Multi-agent business-intelligence pipeline that turns unstructured daily sales reports (plain text,
PDFs, scanned PDFs and photos) into validated, queryable records, then analyzes them against
history for trends, revenue anomalies and low-stock items.

Upload a report, watch each agent work in real time over Server-Sent Events, and get structured data
in PostgreSQL plus an analytics summary.

## How it works

```
             ┌──────────────┐
  START ───► │  Supervisor  │ ──── FINISH ───► END
             └──────┬───────┘
                    │ structured routing decision
       ┌────────────┼──────────────┐
       ▼            ▼              ▼
   Extractor     Analyst     DatabaseAgent
       │            │              │
       └────────────┴──────────────┴──► back to Supervisor
```

The workflow is a [LangGraph](https://github.com/langchain-ai/langgraph) state machine with a shared,
typed state:

| Agent | Responsibility |
|---|---|
| **Supervisor** | Inspects the state and picks the next agent. Uses structured output (`SupervisorDecision`), so routing is always a valid agent name, never free text. |
| **Extractor** | Parses raw report text into an `ExtractedReport`: store, date, and line items (item, quantity, unit price, total, currency) validated with Pydantic. |
| **Analyst** | Calls analytics tools over the history in Postgres: last-30-day sales, low-stock items, and revenue anomalies (days whose revenue is ≥ 2 standard deviations from the mean). Produces an `AnalyticsReport` with a revenue trend and plain-English findings. |
| **DatabaseAgent** | Writes the line items and run summary to PostgreSQL and marks the ingestion run complete. |

**Ingestion.** Text files are read directly. PDFs use embedded text; scanned PDFs with no selectable
text fall back to a vision model (first page rendered to an image). Images go straight to vision OCR.

**Provider-agnostic LLMs.** `app/llm.py` picks the chat model from whichever API key is set: Groq,
Google Gemini, OpenAI or Anthropic. Agents never hard-code a provider.

## Tech stack

- **API:** FastAPI, Server-Sent Events, background tasks
- **Agents:** LangGraph, LangChain, structured outputs
- **Data:** PostgreSQL, SQLAlchemy 2.0, Pydantic v2 (automatic SQLite fallback for local development)
- **Ingestion:** pypdf, Pillow, vision-model OCR
- **Ops:** Docker multi-stage build (non-root runtime user), Docker Compose with Postgres health checks
- **UI:** lightweight dashboard served at `/` (HTML/CSS/JS)

## API

All endpoints except `/health` require either an `X-API-Key` header or the HTTP-only session cookie set
by `/auth/login`.

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/auth/login` | Exchange the API key for a secure session cookie (used by the dashboard) |
| `POST` | `/api/v1/auth/logout` | Clear the session |
| `POST` | `/api/v1/ingest` | Upload a report (multipart `file`); starts the pipeline and returns a `report_id` |
| `GET` | `/api/v1/ingest/stream/{report_id}` | SSE stream of agent progress and the final result |
| `GET` | `/api/v1/history` | Past ingestion runs |
| `GET` | `/api/v1/history/{id}` | One run with its extracted records |
| `GET` | `/api/v1/stats` | Dashboard-wide totals |
| `GET` | `/api/v1/health` | Liveness check |

Interactive docs are at `/docs`.

## Run locally

```bash
cp .env.example .env        # set ONE LLM key (Groq or Gemini have free tiers) and an API_KEY
docker compose up --build
```

- Dashboard: http://localhost:8001
- API docs: http://localhost:8001/docs

Try it with the included sample:

```bash
curl -s -X POST http://localhost:8001/api/v1/ingest \
  -H "X-API-Key: $API_KEY" -F "file=@sample_report.txt"
# then stream progress:
curl -N http://localhost:8001/api/v1/ingest/stream/<report_id> -H "X-API-Key: $API_KEY"
```

Without Docker:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload       # uses SQLite automatically if Postgres is unreachable
```

## Tests

```bash
pytest tests/ -v          # API ingestion test (needs an LLM key in .env)
python test_engine.py     # runs the graph directly and prints every node transition
```

## Project layout

```
app/
  agents/      supervisor, extractor, analyst, database agent
  graph/       LangGraph state and workflow
  tools/       analytics and database tools used by the agents
  services/    file ingestion and vision OCR
  models/      SQLAlchemy models and Pydantic schemas
  api/v1/      FastAPI routes
  static/      dashboard
migrations/    initial Postgres schema
```

## Notes

- The supervisor waits ~13 s between LLM calls to stay under free-tier rate limits (5 requests per
  minute). Remove the delay in `app/agents/supervisor.py` on a paid tier.
- CORS is open only when `APP_ENV=development`.
