# EnterpriseIQ

**Enterprise AI Data Intelligence Agent** for NovaRetail, a synthetic retailer.
It connects business metrics to the data behind them and operational questions
to cited policy excerpts, without sending prompts or data to a hosted model.

[Interactive public demo](https://rajadyavath.github.io/EnterpriseIQ/) ·
[Architecture and API](docs/architecture.md) · [Evaluation](docs/evaluation.md) ·
[MIT license](LICENSE)

![EnterpriseIQ demo showing calculated KPI cards and monthly order volumes](screenshots/enterpriseiq-overview.png)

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
node --test frontend/dashboard.test.js frontend/demo.test.js
& .\.venv\Scripts\python.exe -m evaluation.run
& .\.venv\Scripts\python.exe -m evaluation.run --include-llm
```


### Release review

- **208 Python tests**, **9 JavaScript tests**, **87% Python source statement coverage**.
- Local Gemma 2: **10/14 strict SQL cases**. All ten supported queries matched
  the references; four unsupported requests were blocked rather than
  explicitly abstained. Offline policy retrieval passed **4/4**.
  These small regression sets are not blind accuracy estimates.
- The public site offers interactive period filters, KPIs, anomalies, and
  build-time SQL and policy examples. Free-form questions, live Gemma, the
  full API and transaction replay run locally. No hosted inference is claimed.
- Optional models and dependencies retain their own licenses. No model
  weights or generated database are distributed.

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
to the internet: the local dashboard has no production authentication, tenant
isolation or deployment hardening. The Docker image is app-only and is not a
hosted Gemma service. No generated database, raw CSVs, model weights, or secrets
are needed in Git.

Author: Raja Diyavath

For a private synthetic single-company staging rehearsal, see the [native release runbook](docs/native-staging-release.md).
