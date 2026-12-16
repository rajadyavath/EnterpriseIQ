# SQL safety boundary

Model-generated strings are untrusted. This module deliberately supports a
restricted SQLite analytics dialect: one SELECT, including nonrecursive CTEs,
aliases, joins, and allowlisted aggregate, date, and text functions. SQLGlot
resolves tables and columns against a schema derived from the repository, not
metadata supplied by the model. Explicit database-qualified names and
unsupported functions or operations are rejected.

Execution opens the existing database read-only with query-only mode, and a
SQLite authorizer independently allows only business-table columns, SELECT,
and a fixed set of functions. The execution wrapper caps rows and reports
whether any were omitted; it does not claim a paginated total. A short VM
progress-handler deadline and matching lock-wait bound prevent expensive
queries from running indefinitely under ordinary conditions. The input,
expression tree, and individual database values have separate size limits.
These safeguards complement each other; parsing alone is not an access control.

For generated queries, prefer explicit aliases and date ranges. All monetary
columns are paise. Only use this module for the locally managed synthetic
database. It is not a tenant boundary: authorized business tables include
row-level synthetic data and the module does not provide per-user policies.
Public deployment requires authentication, authorization, request rate and
concurrency limits, and operational review.

Use `execute_safe_query(sql, database_path)` for execution, never the raw
database connection. It returns `columns`, `rows` and `truncated`; on
failure show the public message only, not a traceback or database details.
