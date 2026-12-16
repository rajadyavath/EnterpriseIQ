# Simulated real-time order replay

From the project root after ingesting the synthetic snapshot, run:

```powershell
& .\.venv\Scripts\python.exe -m src.data_engineering.simulation --journal data/processed/simulation.db --limit 10 --interval-seconds 0.2 --emit-events
```

The CLI reads the configured SQLite database in read-only mode. It emits
observations in order date / order ID order, including line count and order
value in integer paise. Status is the final value in the source snapshot,
not the order's unknown historical status at event time. Use `--source`
to select another compatible SQLite snapshot.

The journal is a separate ignored SQLite file. A transaction commits each
event and advances its checkpoint together; if insertion fails, neither
change survives. Rerun with the same source and journal to continue; a
completed replay reports zero new events. A SHA-256 digest binds the journal
to the source event projection so a changed source cannot silently continue
the stream. Use a different journal for a different snapshot. The CLI
refuses the source, configured enterprise database, and unrelated databases
as destinations. It never clears or overwrites existing journal entries.
`--limit` is 1–1,000 events per run, source size is capped at 100,000
orders, and the optional delay is 0–5 seconds between events.

This is a local simulation, not live ingestion, a broker, or a deployment.
The journal is authoritative: an interruption after a commit can cause
the stdout consumer to miss that line, but restart does not duplicate
the event. There is no external exactly-once delivery guarantee.
