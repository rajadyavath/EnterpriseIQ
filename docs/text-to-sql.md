# Text to SQL

The model proposes a SQLite query using the local schema and definitions of
cash, dates and money. It may abstain. The model never receives a database
handle. Its output is accepted only as one SQLite SELECT and must go through
the independent validator and read-only executor, including time and result
limits. Query and values are shown directly to the user; the model is not
asked to rewrite the numerical results. The prompt is not a security control,
and an executable query is not necessarily a semantically correct query.
See the local evaluation report for measured accuracy and limitations.
