# Architecture

```mermaid
flowchart TB
  CFG[Versioned synthetic dataset config] --> GEN[Deterministic generator]
  GEN --> EXPORT[Checksummed CSV exports]
  EXPORT --> INGEST[Typed validation and atomic ingestion]
  INGEST --> DB[(SQLite: 11 tables)]
  DB --> AUDIT[Financial reconciliation]
  DB --> KPIS[KPIs and monthly anomaly detection]
  UI[Local dashboard] --> API[FastAPI on loopback]
  API --> KPIS
  API --> GRAPH[Bounded LangGraph routing]
  GRAPH --> MODEL[Local Ollama / Gemma]
  MODEL --> GUARD[SQLGlot schema checks and SQLite authorizer]
  GUARD --> DB
  GRAPH --> RAG[BM25 and character cosine]
  POLICIES[Synthetic policy Markdown] --> RAG
  RAG --> GRAPH
  GRAPH --> API
  REPLAY[Simulated transaction replay] --> JOURNAL[(Separate replay database)]
  KPIS --> BUILD[Static portfolio build]
  RAG --> BUILD
  BUILD --> PAGES[Public dashboard: no model or database service]
```

The app is designed for a small retailer that needs to answer two kinds of
questions: what happened in the business, and what the policy says to do.
The structured and document paths return different evidence and can abstain
independently. Fixed KPI definitions avoid semantic ambiguity in financial
reporting. The synthetic replay uses a separate journal, not the source
snapshot. The hosted build contains aggregates and selected examples only.

**Stack:** Python 3.11, SQLite, SQLGlot, Ollama/Gemma 2, LangGraph, FastAPI,
vanilla HTML/CSS/JavaScript, pytest, Node test runner, Docker and GitHub Actions.

## Local API

| Endpoint | Method | Notes |
| --- | --- | --- |
| `/api/health` | GET | Process liveness; does not check database or model |
| `/api/kpis` | GET | Optional inclusive `start_date` and `end_date` |
| `/api/anomalies` | GET | Monthly order volume with anomaly eligibility and scores |
| `/api/ask` | POST | JSON `question`, optional `route`: auto, sql, rag, hybrid |
| `/docs` | GET | Interactive OpenAPI specification |
| `/dashboard/` | GET | Same-origin local web UI |

The local API is not a production multi-tenant service. Generated SQL must pass
AST validation, table/column restrictions and a second SQLite authorization
layer. The database is opened read-only; result rows, bytes and execution time
are bounded. The Ollama client does not follow redirects or use proxies. The
assistant can still produce safe SQL that answers the wrong question.

## Next steps

Evaluate a genuinely unseen and expanded question set, report retrieval by
policy type, improve explicit abstention, and test multi-turn analytics.
Before serving a live model on the internet, add authentication and tenant
isolation, per-user quotas, request-size limits, monitoring and a deployment
budget. The static demo intentionally needs none of that infrastructure.
