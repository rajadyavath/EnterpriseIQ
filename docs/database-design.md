# EnterpriseIQ Database Design

## Business Domain

NovaRetail is a fictional retail and e-commerce company.

The dataset is synthetic, reproducible, and explicitly identified as demonstration data.

## Database Engine

SQLite is used for local development and demonstration.

## Tables

| Table | Purpose |
| --- | --- |
| customers | Customer demographics and segmentation |
| categories | Product classification |
| suppliers | Supplier information |
| products | Product catalogue and pricing |
| warehouses | Warehouse locations |
| inventory | Product stock by warehouse |
| orders | Customer order information |
| order_items | Individual order line items |
| payments | Order payment information |
| shipments | Order delivery information |
| returns | Returned order items |

## Data Conventions

- Monetary values are stored as integer paise.
- One Indian rupee equals 100 paise.
- Dates use ISO 8601 date strings.
- Order items preserve historical unit prices and costs.
- Discounts represent total discounts for each order line.
- Foreign keys are enabled on database connections.

## Database Security

- Database connections are read-only by default.
- SQLite read-only URI mode is enabled.
- SQLite query_only mode is enabled for read-only connections.
- Writable connections are reserved for trusted application code.
- Model-generated queries must also pass [SQL safety validation](sql-security.md).

## Reproducibility

The schema is version controlled.

The generated SQLite database is excluded from Git.

Automated tests use isolated temporary databases.

## Current Limitations

- The database is currently empty.
- Cross-table business validation is not yet implemented.
- Each order supports at most one payment and shipment record.
- Each order item supports at most one return record.
- Inventory represents a stock snapshot, not a movement ledger.
- Full SQL agent security is not yet implemented.
- Production database deployment has not been performed.

## Next Phase

Generate and ingest a reproducible synthetic enterprise dataset.
