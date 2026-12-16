# EnterpriseIQ Development Log

## 2026-12-16 | Step 4.12 baseline verified; Step 4.13 completed

- **Baseline:** Windows, Python 3.11.9 from `.venv\Scripts\python.exe`.
  The `main` branch had three local commits (HEAD `7aba63b`) and untracked
  Phase 4 files. Pytest: 88 passed, 81% statement coverage. The exported
  snapshot contained 95,502 synthetic records; all 20 quality checks passed.
- **Implementation:** Added `src/data_engineering/ingestion.py`, a command-line
  loader for a complete verified CSV snapshot, with a new or empty SQLite
  target. Reused the existing reader, validator, schema, managed connection
  and foreign-key-ordered parameterized inserts. Existing generation,
  validation, and database code was not changed.
- **Decision:** Preflight validation detects bad source data before opening
  the target. A single `BEGIN IMMEDIATE` transaction locks out other writers
  before checking whether the target is empty, includes schema creation and
  all inserts, and commits only after count, foreign-key and integrity checks.
  Existing rows are never deleted, replaced or upserted.
- **QA:** 97 tests passed; 82% overall statement coverage and 94% in ingestion.
  Nine new tests cover round-trip values, repeat-load refusal, invalid CSVs,
  failed payment reconciliation, late constraint and row-count errors,
  rolling back new schema, and both CLI outcomes.
- **Live local run:** Loaded the previously empty
  `data/processed/enterprise.db` through the CLI. An independent read-only
  connection verified all 11 counts against the manifest (95,502 total),
  `integrity_check` returned `ok`, and `foreign_key_check` found no violations.
  Git ignores the generated database, raw manifest and local environment file.
  The Phase 4 changes remain uncommitted; nothing was pushed or deployed.
- **Interview point:** A clean input does not guarantee a successful write.
  Simulating a late payment-table failure proves that earlier parent/table
  inserts roll back. Rejecting nonempty destinations makes accidental reruns
  safe without needing destructive cleanup.
- **Limitations and next steps:** Snapshot bootstrap only; no incremental
  writes, merge, event processing or financial reporting. A failed first load
  may leave an empty SQLite file even though schema and rows roll back.
  Next: a standalone financial reconciliation report that distinguishes
  expected payments, money actually collected and refunds, using integer
  paise, followed by Phase 4 tests, documentation and local commit prep.
  The LLM, agent, API, dashboard, benchmarking and deployment roadmap
  remain outside this checkpoint.

## 2026-12-16 | Phase 4 closed: financial reconciliation

- Added a read-only, integer-paise reconciliation report. It calculates order
  line totals and refunds separately before joining, so the payment isn't
  repeated for every item. Expected values, collected cash, pending/failed
  amounts, and refunds are separate; this is not a bank ledger.
- Verified the baseline plus four reconciliation tests: 101 Phase 4 tests
  passed. Independent CLI run on the loaded synthetic snapshot audited 15,000
  orders with no exceptions: 37,457,614,495 paise paid, 851,190,530 refunded,
  and 36,606,423,965 net. The previous ingestion audit reported 20 passing
  data quality checks across the same 95,502 records.
- Added operator and interview notes in docs/financial-reconciliation.md.
  No datasets, databases, model weights, or secrets were staged. No remote
  publication or spending.

## 2026-12-16 | Local application and release preparation

| Phase | Implemented and verified | Decision or limitation |
| --- | --- | --- |
| 5: Local model | Loopback Ollama client; 11 focused tests. Cached Gemma 2 2B generated READY; Ollama reported its loaded 1.9 GB runner 100% on GPU, context 4,096. | Single bounded model call at a time in app; no cloud model, automatic download or hosted tracing. First smoke took 47.284 s; warm behavior differs. |
| 6-7: Text-to-SQL and safety | 10 Text-to-SQL tests and 29 SQL safety tests. Real SQLite aggregates returned 15,000 orders; a deadline stopped an expensive query. | Parse and qualify one SELECT; independent read-only connection and authorizer, output and time limits. Explicit scope and dates guide the model; correct syntax alone cannot establish meaning. |
| 8: RAG | 16 tests; 4/4 small policy cases. Real CLI retrieved cited local policy text and abstained on irrelevant text. | BM25 plus offline character vectors; no extra model/runtime required. Cached MiniLM weights alone do not provide a runnable optional neural backend. |
| 9, 11, 12: App | LangGraph, FastAPI and static dashboard. Verified health, page/assets, KPI and anomaly APIs, populated policy citations, and live SQL over native Windows loopback. | Deterministic routes, capped outputs and original source evidence. No production auth, tenant isolation or public server. |
| 10: Business analytics | 19 focused tests; 16 computed KPI fields matched an independent CSV calculation. Detector flagged August 2025 (196 orders) plus four seasonal highs. | Robust monthly comparison is not seasonally adjusted; fixed KPI SQL remains the trusted path for known metrics. |
| Replay | 13 focused tests; replayed 3 events then resumed for 2 more in a separate journal; source hash unchanged. | Atomic event/checkpoint with source fingerprint; simulation only, not a real-time external broker. |
| Evaluation | Gemma 2: 7/9 baseline plus 3/5 follow-up, 10/10 answerable cases; four unsupported prompts were blocked but did not explicitly abstain. Gemma 3 1B scored 0/5 on the same follow-up. | Keep Gemma 2. Results are small regression sets, not general accuracy. Nonzero live benchmark exit preserved. See docs/evaluation.md. |
| CI, Docker and delivery | 206 Python tests passed, 87% statement coverage, 7 JavaScript tests passed, and pip check found no broken requirements. Workflow and app-only Docker definition added; configuration checked locally. Resume guide and release checklist included. | Docker Linux daemon was unavailable; image build/run and GitHub CI were not verified. Native localhost is the verified no-cost demo. No spend, push, public release, tag or deployment. |

Local commits: Phase 4 f2e393b; Ollama 0e88aa8; Text-to-SQL/security cff914f;
RAG ea9ce30; analytics 3635efe; workflow/API/dashboard cb8c1ff; replay 399ec3d;
evaluation f0bb6e6. Remaining work for publication: review the proposed license
and public artifacts, validate Linux/Docker and CI, and obtain owner approval.
Broaden the SQL evaluation and unsupported-intent handling before any
business use. A free end-to-end hosted deployment was not verified.

### Clean checkout verification

A clean Windows scratch checkout exported from commit `33795ed` passed all 206 Python tests, all seven dashboard JavaScript tests, and the 4/4 model-free policy check using the existing project venv. The checkout contained no `.env`, local venv, or generated enterprise database. This verifies the tracked source on Windows, not a fresh dependency installation, Linux, Docker, or hosted CI.

## Public release review

- Added the approved MIT license, API reference, architecture diagram,
  genuine dashboard capture and isolated synthetic GitHub Pages build.
- Reviewed tracked source, historic paths and author metadata. Sanitized
  the public copy to exclude the original personal email and local model-cache
  path; the original private Git history is preserved.
- Windows release review: 208 Python tests, 9 JavaScript tests, 87% source
  statement coverage, clean pip check and a successful synthetic Pages build.
  Browser rendered 15,000 orders; per-year totals were 7,245 and 7,755.
  OSV reported zero matches for 65 pinned packages at review time; this is
  not a general security guarantee. No live model or benchmark was rerun.
- The public demo does not expose the FastAPI, SQLite or Ollama services.
