# EnterpriseIQ: resume and interview prep

## Resume bullets

**EnterpriseIQ | Local AI Business Intelligence**
*Python, SQLite, Ollama/Gemma, SQLGlot, LangGraph, FastAPI, JavaScript*

- Built a transactional SQLite ingestion pipeline for 95,502 synthetic records across 11 tables, with 20 data-quality checks and automated tests for late-write rollback and safe reruns.
- Implemented a local Gemma text-to-SQL workflow with independent SQL validation, read-only bounded execution, and a separate hybrid policy retriever that cites source files and lines.
- Built a FastAPI dashboard for financial and operational metrics, monthly anomaly screening, and questions over SQL data and policy documents; added a resumable local replay of historical order observations.

Use two bullets when space is tight. For a data engineering role, lead with
ingestion and keep the dashboard bullet. For an AI/ML role, lead with text to
SQL and policy retrieval. Mention the data is synthetic either way.

## 30-second explanation

> I built EnterpriseIQ to answer routine questions without making people switch between a SQL report and a policy handbook. I generated and loaded 95,502 synthetic retail records into SQLite, then used local Gemma to propose read-only SQL. A separate retrieval path finds and cites policy passages. I wired both into a FastAPI dashboard and added reconciliation and anomaly checks. The biggest lesson was separating what the AI suggests from what the application can safely execute and what the data can actually prove.

## Interview questions

### 1. Why bother with a transaction if you validate the CSVs first?

I use manifest and data-quality checks to catch bad inputs before opening the
destination. A valid export can still fail at write time. I start one SQLite
write transaction, load parent tables before child tables, and check the
destination before committing. A late payment-table failure rolls back
earlier inserts. The loader refuses a populated target, so an accidental
rerun can't replace the working snapshot. That's a deliberate tradeoff:
reliable bootstrap now, incremental ingestion as a separate problem.

### 2. How do you avoid double-counting money?

I use integer paise to avoid floating-point rounding for stored money. I
aggregate order lines, payments, and refunds separately before combining the
results. If an order has three lines, joining a single payment directly to
all three and summing would count it three times. I distinguish booked order
value, paid amounts, and settled refunds. The dashboard attributes flows to
the original order cohort; it's not a bank ledger or a revenue recognition
system.

### 3. What's between the model and the database?

Gemma proposes SQL. SQLGlot checks the query against the known schema and
restricted SQL rules, and SQLite executes it through a separate read-only
connection with its own authorizer, time bound, and row cap. The model has no
database handle, and the application returns values from the query rather
than asking the model to restate the numbers. Safety and correctness differ:
an allowed query can still use the wrong date or metric. The current database
is synthetic and local; I'd add identity-based authorization before exposing
any real business data.

### 4. Why two retrieval methods?

BM25 helps when the question and policy share useful terms. Character n-gram
TF-IDF offers a second view that can tolerate some spelling and word-form
variation; it doesn't provide neural semantic understanding. I fuse the
two rankings, show the source file and line range, and abstain when there is
no qualifying evidence. An optional CPU MiniLM path is designed for a local
snapshot, but native MiniLM inference wasn't verified in the project venv.
The default retriever works offline and doesn't compete with Gemma for GPU
memory.

### 5. Why use Gemma and LangGraph on a laptop?

A small, locally cached Gemma 2 2B model keeps inference on the laptop, with
one model request at a time and bounded input/output. In one local API
smoke run, cached Gemma replied and Ollama reported 100% GPU for its loaded
runner at a 4,096-token context. That observation on the RTX 3050 laptop
doesn't measure answer accuracy, sustained throughput, or GPU speedup.
LangGraph makes the
SQL, policy and combined paths explicit, without a general-purpose agent
loop. Automatic routing is heuristic, so the dashboard offers explicit
route choices. The same-origin FastAPI dashboard keeps the local demo simple
and needs production authentication before public use.

### 6. Is the transaction replay actually real-time?

It simulates historical order observations with controlled pacing. It writes
the event and its checkpoint in the same transaction to a separate SQLite
journal, so restarting doesn't duplicate committed journal events. It uses
the source snapshot's final status, not a recovered event-time status. A
consumer can miss a printed line if the process stops after commit but before
printing. This doesn't demonstrate live commerce ingestion, a durable
external broker, or exactly-once delivery to other systems.

### 7. What did anomaly detection actually find?

The local run flagged the injected August 2025 dip: 196 orders versus a
586-order peer median. It also flagged October and November peaks in both
years. That's a useful limitation to explain: the detector looks for
unusual volume and doesn't adjust for holiday seasonality. A flag is a reason
to investigate, not proof of a problem. I'd evaluate against known events and
a seasonal baseline before using it for operational alerts.

## Demo in an interview

1. Load the dashboard and change the order date range. Explain which figures
   follow the order cohort and why inventory remains a snapshot.
2. Ask a simple SQL question, such as "How many orders are there?" Show the
   SQL and result, and explain how you would verify it with a known query.
3. Ask "What proof is needed for a refund?" and show a policy citation.
4. Point out the August dip and the seasonal flags. Explain what the
   detector can't establish.

Know where to find the evidence: [ingestion](data-ingestion.md),
[reconciliation](financial-reconciliation.md), [SQL safety](sql-security.md),
[retrieval](rag.md), [local model](local-model.md), [application](application.md),
[dashboard](dashboard.md), [analytics](analytics.md), and [replay](simulation.md).
Use measured evaluation results only when you can name the dataset, sample
size, scoring method, and limitations. Don't claim production deployment,
real customer data, overall model accuracy, or GPU speedups from a smoke test.
