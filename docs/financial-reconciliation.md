# Financial reconciliation

Run from the project root after transactional ingestion:

```powershell
& .\.venv\Scripts\python.exe -m src.data_engineering.reconciliation
```

The report separates expected non-cancelled order value, cancelled order value,
paid amounts, pending and failed payment records, recorded refunds, and net
cash (paid less refunded). All monetary arithmetic is in integer paise. This
cash proxy is not recognized revenue, a bank settlement, or a general ledger.
The generated data models one payment per order and one return per line item;
a payment labelled Refunded without a usable cash event is flagged rather
than guessed. Refunds are prorated using integer division, consistent with
the synthetic generator.

Orders and recorded refunds are aggregated separately before joining. Summing
after a raw order-item/return join can count one payment more than once.
Both audit queries share a read-only database snapshot. `--issue-limit` caps
examples, never the counts. Exit code 0 means a nonempty passing audit; 1
means a failed or empty audit. The output identifies affected order or return
IDs where available. No corrections are made to source records.
