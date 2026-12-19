# EnterpriseIQ

**A local-first analytics and policy assistant for NovaRetail, a synthetic retailer.** Explore order, payment and inventory metrics, ask questions of the database, or look up a policy and see the passage behind the answer. The full application runs on FastAPI, SQLite and optional local Gemma inference through Ollama.

[Public dashboard preview](https://rajadyavath.github.io/EnterpriseIQ/) · [Architecture](#architecture) · [Run the full app](#run-the-full-app) · [Private staging runbook](docs/native-staging-release.md) · [Evaluation](docs/evaluation.md)

| What you can open | What it actually runs |
| --- | --- |
| **Public GitHub Pages preview** | Interactive period filters, charts and prepared examples from the synthetic snapshot. No live API, free-form questions or hosted model. |
| **Full local application** | FastAPI dashboard, live SQLite metrics, anomaly reports, policy retrieval, guarded Text-to-SQL with local Ollama, and a separate synthetic transaction replay journal. |
| **Private staging profile** | A signed-in, loopback-only setup with database readiness checks, bounded analysis concurrency and a verified backup/restore procedure. Not an internet-facing or multi-tenant deployment. |

## Follow one question

> **How long does finance have to process an eligible refund?**

1. **Ask in the dashboard.** Leave the data source on **Auto** and press **Ask**. The browser posts the question and route to `/api/ask`. Overview date filters do not carry into questions.
2. **Choose the source.** FastAPI hands the request to a bounded LangGraph workflow. The policy cue “eligible” sends this example to document search. BM25 keyword ranking and character-vector similarity rank local policy passages.
3. **Return the evidence.** The app quotes the top passage and returns its filename and line range. This example returned **five business days** from [`returns.md`, lines 1–5](docs/policies/returns.md#L1-L5). No SQL query or Gemma call produced that answer.

![Visual record of a real private FastAPI request, showing the question, successful policy route and quoted refund evidence](screenshots/backend-policy-evidence.svg)

*Selected fields from the running private backend, formatted for readability. This is an API response capture, not a screenshot of the dashboard or a hosted result.*

For a **business-data** question, such as “How many completed orders were recorded in 2025?”, Gemma proposes a SQLite query from the question and known schema. The app validates the query and executes it with read-only SQLite controls and resource limits. The **database**, not the model, supplies the rows. A combined question can use both paths and report a partial result if one source is unavailable. Syntactically safe SQL can still answer the wrong question; inspect the generated query before relying on its output.

## Architecture

```mermaid
flowchart TD
  UI["Browser · local dashboard"] --> API["FastAPI · loopback API"]
  API --> ACCESS["Access profile · sign-in in private staging"]
  ACCESS -->|"GET /api/kpis or /api/anomalies"| KPIS["Fixed KPI and anomaly queries"]
  ACCESS -->|"POST /api/ask"| ROUTER["LangGraph · auto or selected route"]
  ROUTER -->|"SQL or both"| GEMMA["Ollama / Gemma · proposes SQL"]
  GEMMA --> GUARD["SQLGlot validation · read-only SQLite execution and limits"]
  GUARD -->|"Query runs"| DB[("SQLite · 11 synthetic business tables")]
  DB -->|"Query rows"| RESULT["Results · rows, citations, or partial answer"]
  KPIS --> DB
  ROUTER -->|"Policy or both"| SEARCH["Local policy search"]
  DOCS["Synthetic policy Markdown"] --> CHUNKS["Text chunks with filename and line ranges"]
  CHUNKS --> SEARCH
  SEARCH --> BM25["BM25 keyword ranking"]
  SEARCH --> COS["Character n-gram cosine ranking"]
  BM25 --> FUSION["Reciprocal rank fusion · top passages"]
  COS --> FUSION
  FUSION -->|"Cited passages or no evidence"| RESULT
  RESULT -->|"JSON response"| UI
  subgraph DATA["Offline data preparation"]
    GEN["Deterministic generator"] --> CSV["Checksummed CSV exports"]
    CSV --> INGEST["Typed validation and atomic ingestion"]
  end
  INGEST --> DB
  subgraph DEMO["Separate public preview · no live API or model"]
    SNAP["Prepared snapshot metrics and selected examples"] --> PAGES["GitHub Pages dashboard"]
  end
```

The policy route returns cited excerpts without calling Gemma. The SQL route uses Gemma to propose a query, but SQLite supplies the data. The public preview serves prepared output, not requests to this backend.

### Request flow at a glance

![Architecture showing the browser, FastAPI, the LangGraph routes, the SQLite and local model branch and the policy search branch](screenshots/enterpriseiq-request-flow.svg)

- **Data pipeline:** reproducible synthetic CSVs, input checks, all-or-nothing SQLite ingestion and read-only reconciliation in integer paise. The default snapshot contains **95,502 records across 11 tables**, including **15,000 orders**.
- **Reporting:** fixed KPI queries and monthly anomaly signals run without a model. Only complete months with sufficient history are scored. In the private backend capture, `GET /api/kpis` returned **15,000 total orders** and **13,453 completed**.
- **Replay:** writes simulated events to a resumable journal separate from the reporting database. It is not a production event stream.

<details>
<summary>See the public preview screenshot</summary>

![Public GitHub Pages dashboard with period selector, KPI cards and monthly order volume](screenshots/enterpriseiq-overview.png)

*Public preview, shown separately from the live API evidence above.*

</details>

## Run the full app

Use Python 3.11. The following commands are for Windows PowerShell from the repository root. If an existing virtual environment already has the locked dependencies, reuse it without reinstalling.

```powershell
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
```

For a **fresh database only**, generate and ingest the snapshot. Skip these two commands if a database is already loaded: ingestion intentionally refuses to overwrite existing rows.

```powershell
& .\.venv\Scripts\python.exe -m src.data_engineering.exporter
& .\.venv\Scripts\python.exe -m src.data_engineering.ingestion
```

Start the loopback service:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

Open the [local dashboard](http://127.0.0.1:8000/dashboard/) or [API docs](http://127.0.0.1:8000/docs). [Configure local Ollama and Gemma](docs/local-model.md) only if you want free-form SQL questions. For authenticated staging, follow the [separate Linux staging runbook](docs/native-staging-release.md).

## What was verified

| Check | Result and scope |
| --- | --- |
| Private staging regression | **227 Python tests and 9 dashboard tests** passed in the cloud workspace. GitHub’s [review-branch CI](https://github.com/rajadyavath/EnterpriseIQ/actions/runs/50518407301) passed Python and dashboard checks; its optional container job was skipped. |
| Recovery and failure handling | Restored the **95,502-row** snapshot to a separate database and verified consistent KPIs in a fresh process. Checked access denial, database readiness through file removal and restoration, and rejection of excess concurrent analyses. |
| Fresh private API walkthrough | Anonymous KPI request denied; authenticated KPI and policy requests succeeded. An unrelated policy question abstained; a SQL question reported unavailable when Ollama was intentionally off. |
| Original model evaluation | Gemma 2 answered **10/14** strict SQL cases: all ten supported queries matched their references; four unsupported cases were blocked rather than explicitly abstained. Policy retrieval passed **4/4**. These small regression sets are not blind accuracy estimates. |

The staging upgrade was verified on Linux. **The upgraded Windows runtime and staging container have not been verified.** Private staging is single-company, uses local credentials and is not meant for internet exposure. There is no public live inference endpoint. Generated databases, model weights and secrets are not distributed.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q --cov=src --cov-report=term
node --test frontend/dashboard.test.js frontend/demo.test.js
& .\.venv\Scripts\python.exe -m evaluation.run
```

## Documentation

[Architecture and API](docs/architecture.md) · [Data model](docs/database-design.md) · [Ingestion](docs/data-ingestion.md) · [Reconciliation](docs/financial-reconciliation.md) · [SQL safety](docs/sql-security.md) · [Policy retrieval](docs/rag.md) · [Replay](docs/simulation.md) · [Evaluation](docs/evaluation.md) · [Staging checkpoints](docs/production-checkpoints.md) · [Development log](DEVELOPMENT_LOG.md)

**Raja Diyavath** · [MIT license](LICENSE)
