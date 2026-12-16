# EnterpriseIQ
## Enterprise AI Data Intelligence Agent

A local, original business intelligence application for asking questions about a
synthetic retailer. The dashboard combines read-only SQLite analytics and
cited policy evidence. A cached Gemma model running on Ollama can propose SQL;
the model never receives a database connection.

### Run locally

Use Python 3.11. The commands below are for Windows PowerShell, from this
directory. Reuse the project's existing virtual environment if present.

```powershell
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
```

For a **fresh database** only, generate and ingest the snapshot:

```powershell
& .\.venv\Scripts\python.exe -m src.data_engineering.exporter
& .\.venv\Scripts\python.exe -m src.data_engineering.ingestion
```

Start the local web app:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

Open [the dashboard](http://127.0.0.1:8000/dashboard/) or [API docs](http://127.0.0.1:8000/docs).
Start [local Ollama](docs/local-model.md) for Text-to-SQL. KPIs, anomalies and
policy evidence work without it. If the database is already loaded, skip
export and ingestion; ingestion intentionally refuses to replace existing rows.

### What the local build includes

- **Data:** Reproducible NovaRetail data, checksummed CSVs, typed validation,
  all-or-nothing SQLite ingestion and a read-only financial reconciliation.
  The default snapshot has 95,502 synthetic records in 11 tables.
- **AI:** Ollama/Gemma, guarded Text-to-SQL, local hybrid policy retrieval and
  a bounded LangGraph with separate SQL, policy and combined routes.
- **Application:** FastAPI, a dependency-free dashboard, business KPIs,
  monthly anomaly analysis and resumable simulation in a separate journal.
- **Evaluation:** Model-free regression tests, live SQL execution comparisons
  and retrieval checks. Safe SQL can still mean the wrong thing. Use the
  fixed KPI endpoints or confirm generated SQL before relying on its numbers.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --cov=src --cov-report=term
node --test frontend/dashboard.test.js
& .\.venv\Scripts\python.exe -m evaluation.run
& .\.venv\Scripts\python.exe -m evaluation.run --include-llm
```

### Documentation

- [Application architecture and runbook](docs/application.md)
- [Schema](docs/database-design.md), [ingestion](docs/data-ingestion.md),
  [financial reconciliation](docs/financial-reconciliation.md)
- [Text-to-SQL](docs/text-to-sql.md), [SQL safety](docs/sql-security.md),
  [retrieval](docs/rag.md), [analytics](docs/analytics.md),
  [dashboard](docs/dashboard.md), [replay](docs/simulation.md)
- [Evaluation and limitations](docs/evaluation.md),
  [development log](DEVELOPMENT_LOG.md),
  [release preparation](docs/release-preparation.md),
  [resume and interview guide](docs/resume-and-interview.md)

Native localhost is the tested end-to-end setup. Do not expose this prototype
to the internet: the dashboard has no production authentication, tenant
isolation or deployment hardening. The Docker image is app-only and is not a
hosted Gemma service. No generated database, raw CSVs, model weights, or secrets
are needed in Git.

Author: Raja Diyavath
