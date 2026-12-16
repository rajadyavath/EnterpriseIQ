# Transactional snapshot ingestion

`data/raw` contains generated CSVs and `manifest.json`. Generate them with
`python -m src.data_engineering.exporter` if you do not already have an export.
For a safe trial, choose a new SQLite database:

```powershell
& .\.venv\Scripts\python.exe -m src.data_engineering.ingestion --database data/processed/enterprise-trial.db
```

Without `--database`, the loader uses the configured database path. Use
`--raw-dir` to select a different verified export. The destination may be new or
already initialized, but none of the 11 application tables may contain rows.
Running ingestion twice refuses the second load and leaves the first snapshot intact.

The reader verifies the manifest, hashes, row widths and counts, then converts
cells to schema types. The existing quality validator checks the source before
the destination is opened. The loader takes a SQLite write lock with
`BEGIN IMMEDIATE`, creates any missing schema, inserts parents before children
using bound parameters, and checks destination counts, foreign keys and SQLite
integrity before one commit. A failure after the transaction starts rolls back
schema and data changes; SQLite can still leave an empty file for a new path.

This is a one-time snapshot bootstrap, not an append, merge, or real-time
ingestion interface. The quality checks compare recorded payments and refunds
to order-item amounts; a dedicated financial report is a separate next step.

**Interview takeaway:** Preflight validation and database atomicity solve
different problems. A valid CSV can still fail at write time. The rollback tests
simulate failures late in the load and verify that rows inserted earlier do not
survive. The application keeps analytics connections read-only.
