# Run the local application

1. Generate and ingest a snapshot if the local database is empty. See
   [ingestion](data-ingestion.md).
2. Start the [local Ollama server](local-model.md) if you want natural-language
   SQL. Policy excerpts and fixed KPI reports do not need a running model.
3. From the repo root, run:

```powershell
& .\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/dashboard/ or use /docs for the OpenAPI UI.

The LangGraph has four nodes: classify, structured query, policy retrieval and
format. It is a bounded branch, not an agent with general-purpose shell or
network tools. Auto mode distinguishes policy words and quantitative requests;
explicit SQL, policy and combined modes are available when the heuristic gets
the intent wrong. Split combined questions with a semicolon. Structured values
are emitted directly, while policy answers quote the highest-ranked passage
and show citations rather than asking the model to invent a synthesis.
The workflow runs without hosted tracing or a model account. One model request
runs at a time in the app process to fit the laptop's resources.

The API and dashboard are intended for loopback access, use the same origin,
and have no production authentication or tenant isolation. Do not expose the
port to your network or the internet. Only synthetic records are bundled.
A liveness check does not assert that Ollama or the dataset is ready.
