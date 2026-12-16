# Release preparation and deployment feasibility

The public portfolio site uses the [model-free Pages build](public-demo.md). The local-only image and checklist below describe the original release candidate, not a publicly hosted API.

## Verify locally before preparing a release

Use Python 3.11 and the committed dependency lock. From the repository root on
Windows PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\python.exe -m pytest -q --cov=src --cov-report=term
node --check frontend/dashboard.js
node --test frontend/dashboard.test.js
```

Reproduce the synthetic data from the committed config; do not ship the
generated SQLite database or raw exports. Start the application from the
repository root, with a local Ollama service if testing generated SQL:

```powershell
& .\.venv\Scripts\python.exe -m src.data_engineering.exporter
& .\.venv\Scripts\python.exe -m src.data_engineering.ingestion
& .\.venv\Scripts\python.exe -m src.data_engineering.reconciliation
& .\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

Ingestion refuses to replace populated application tables. On a machine with
an existing snapshot, keep it; do not blindly regenerate or overwrite. Use
a clean clone for repeatable release validation. Open
http://127.0.0.1:8000/dashboard/ and test health, a date-filtered KPI query,
an anomaly query, evidence retrieval, and a model-backed query if Ollama is
available. Report the actual evaluation mode, environment and results. The
health endpoint checks the server, not the database or the model.

## App-only Docker image

With Docker Desktop already running in Linux-container mode, use:

```powershell
docker build -t enterpriseiq:local .
$data = (Resolve-Path '.\data\processed').Path
docker run --rm -p 127.0.0.1:8000:8000 --mount "type=bind,source=$data,target=/app/data/processed,readonly" enterpriseiq:local
```

Publish the port to **host loopback only** as shown. The image listens on its
container interface so Docker can forward that loopback port; it does not
publish a port by itself. The runtime uses an unprivileged user and the image
copies only application code, config, synthetic policies, and dashboard
assets. The host database is a read-only mount, not embedded in the image;
ensure its file and directory are readable by the container user. Without a
mounted database, the UI and health check can load, but analytics need data.

Ollama loopback inside Docker points to the container itself, not the
host's Ollama. This image deliberately includes no model or Ollama daemon.
Analytics and policy evidence can work without the model; model-backed SQL
is unavailable in the default container. For end-to-end Gemma on the RTX
3050, use the native Windows workflow above. Do not expose the Ollama or
EnterpriseIQ listener on the LAN just to fix container connectivity.

The optional manual GitHub Actions workflow can build and smoke-test the
image on the runner; it never pushes an image or deploys. Docker Desktop's
Linux daemon was unavailable on the authoring laptop, so a local image
build/run was not verified. GitHub Actions was not triggered as part of
local release preparation.

## Pre-publication checklist

1. Inspect the entire index and history (`git status --short`,
   `git diff --cached --name-only`, `git log --oneline`), not just
   `.gitignore`. Confirm no local settings or tokens, generated data,
   benchmark payloads with sensitive information, databases or sidecars,
   caches, model weights, or sensitive screenshots were ever tracked.
   Review generated evidence manually. Removing a file from the working tree
   does not remove it from history.
2. Run the full suite in a clean checkout and verify the package on Linux
   as well as the Windows laptop. Verify the Docker build and runtime smoke
   check before calling the container reproducible. Re-run AI evaluation
   only where the real model is available; report fixtures separately.
3. Confirm the repository's intended license, third-party attributions, and
   rights to any screenshots or artifacts. Record the exact supported
   runtime and limits in release notes; avoid claiming production readiness.
4. Prepare the release notes and tag name. Get separate owner approval
   before pushing to a public repository, creating a public tag/release or
   artifact, or deploying. No public target, registry, or deployment is
   configured here.

## Zero-cost recommendation

Use the native localhost demo and optionally record a sanitized walkthrough.
This uses the existing laptop and preserves the local model and local data
boundary. The app-only container is a portable demo option once verified,
not a hosted AI service. An internet-facing demo would need authentication,
rate limiting, a deliberate trusted-host and HTTPS setup, abuse controls,
and permission to publish only synthetic inputs. Even a model-free public
demo requires privacy and resource review. A hosted Gemma service would
add an unverified memory, model-runtime, and uptime budget; no free hosted
solution is assumed or tested. No deployment, paid plan, or billing
registration was attempted.

### Checked hosting options (December 16, 2026)

- [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/creating-a-github-pages-site)
  can host a static project page, screenshots or a narrated demo, not the
  Python API or Ollama. The interactive dashboard would need a deliberately
  model-free static variant or a separate backend; this repo does not ship
  an internet-ready backend.
- [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview)
  documents that creating a new Gradio or Docker Space needs a paid plan,
  even though CPU Basic has no hourly hardware charge. A Static Space cannot
  run this backend. Neither is an end-to-end zero-spend solution for this build.

Recommendation: keep live inference local and, after approval, publish a
sanitized static walkthrough. Treat hosted dynamic deployment as unverified.

## Proposed release summary (draft)

Suggested release: `v0.1.0` local demo. No Git tag or remote release exists.

- Reproducible 11-table synthetic data pipeline, snapshot ingestion, financial
  reconciliation and read-only analytics.
- Local Gemma-backed guarded SQL, offline cited policies, LangGraph workflows,
  a FastAPI dashboard and isolated order replay.
- Verified native Windows workflow: 206 Python tests, 7 frontend tests, one live
  HTTP/model smoke and the small benchmark in [Evaluation](evaluation.md).
- Not a public service: Docker build and hosted CI are unverified, unsupported
  natural-language requests do not always abstain cleanly, and there is no
  production authentication. Do not include the SQLite data, raw exports,
  private screenshots, models, secrets or local benchmark output in a release.

### Clean checkout verification

A clean Windows scratch checkout exported from commit `33795ed` passed all 206 Python tests, all seven dashboard JavaScript tests, and the 4/4 model-free policy check using the existing project venv. The checkout contained no `.env`, local venv, or generated enterprise database. This verifies the tracked source on Windows, not a fresh dependency installation, Linux, Docker, or hosted CI.
