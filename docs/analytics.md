# Business KPIs and anomaly detection

Run locally from the repository root against the ingested SQLite database:

```powershell
& .\.venv\Scripts\python.exe -m src.analytics.business kpis
& .\.venv\Scripts\python.exe -m src.analytics.business anomalies --start 2024-01-01 --end 2025-12-31
```

Specify `--database` to use another ingested snapshot. The Python functions are
`get_kpis(database_path=None, *, start_date=None, end_date=None)` and
`get_order_anomalies(database_path=None, *, start_date=None, end_date=None)`.
Dates are inclusive ISO dates (`YYYY-MM-DD`) or Python date objects.

## KPI definitions

- The date period selects **order cohorts**. All statuses contribute to order
  counts, ordered units, and gross/booked order value. Booked equals gross
  less line discounts, not revenue or recognized sales.
- Collected cash counts `Paid` payments only. Refunded cash counts settled
  `Refunded` return rows only. Net collected equals collected less refunded.
  These amounts are attributed to the original order date, including when a
  payment or return happened later. This is not a date-period cash ledger,
  general ledger, or financial reconciliation report. The generated data uses
  item-level refunds and does not transition payment rows to `Refunded`.
- On-time delivery uses actual delivery date on or before the expected date.
  Only delivered shipments with an actual date count in the denominator. No
  delivered shipments yields null, not zero percent.
- Inventory is always the current snapshot, even when an order period is set.
  Quantity at or below reorder level counts as low stock.
- The SQL aggregates order lines, payments, returns and deliveries separately
  before combining results. This avoids counting the same payment repeatedly
  when an order has multiple items. All money uses integer paise.

## Volume anomaly method

Count all orders by month. Months inside the observed date range with no rows
are zero-filled. Edge months that are incomplete by the requested or observed
bounds are shown but not scored. With at least six other complete months,
compare each month with the leave-one-out median. The robust scale is the
larger of 1.4826 times median absolute deviation or the square root of the
median count (at least 1). An anomaly needs an absolute score of at least 3.5
and a difference of at least 25% of baseline and three orders. The returned
direction is high or low. Null score means not enough eligible history.

This is a retrospective screening signal, not a forecast, proof of wrongdoing,
or a seasonal adjustment. Holiday demand, missing collection, and promotions can
all create flags. Zero-filling assumes the snapshot covers the interior months;
a missing ingestion month could be a data outage, not real lost demand.
Use known event dates or seasonal models before operational decisions.
