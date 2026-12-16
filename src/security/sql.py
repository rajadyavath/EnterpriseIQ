"""Fail-closed read-only SQL execution for model-generated analytics."""
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from pathlib import Path
import sqlite3
from time import monotonic

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope

from src.config import settings
from src.data_engineering.reader import get_column_schema
from src.database.connection import get_connection


class QuerySafetyError(ValueError):
    """A safe, public query error without SQL or database details."""


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: tuple[tuple[object, ...], ...]
    truncated: bool


_SQLITE_FUNCTIONS = frozenset("""
abs avg char coalesce count date datetime dense_rank glob ifnull instr julianday
lag lead length like lower ltrim max min nullif rank replace round row_number
rtrim strftime substr substring sum time total trim typeof unicode upper
""".split())

_AST_FUNCTIONS = _SQLITE_FUNCTIONS | frozenset("""
case cast if time_to_str str_to_time ts_or_ds_to_date ts_or_ds_to_timestamp timestamp_trunc
""".split())

_MAX_SQL = 8192
_MAX_NODES = 450
_MAX_ROWS = 10000
_MAX_RESULT_BYTES = 2 * 1024 * 1024
_MAX_SECONDS = 10


@lru_cache(maxsize=1)
def _schema() -> dict[str, dict[str, str]]:
    return {
        table: {column: spec["type"] for column, spec in columns.items()}
        for table, columns in get_column_schema().items()
    }


def validate_sql(sql: str) -> str:
    """Accept one bounded SQLite SELECT over the known business schema."""
    if not isinstance(sql, str) or not sql.strip() or len(sql) > _MAX_SQL:
        raise QuerySafetyError("Expected one nonempty, bounded SELECT query.")

    schema = _schema()
    try:
        statements = sqlglot.parse(sql, read="sqlite")
        if len(statements) != 1 or not isinstance(statements[0], exp.Select):
            raise QuerySafetyError("Only one read-only SELECT is permitted.")
        query = statements[0]
        for count, node in enumerate(query.walk(), start=1):
            if count > _MAX_NODES:
                raise QuerySafetyError("Query is too complex.")
            if (
                isinstance(node, (exp.DDL, exp.DML, exp.Command, exp.Into,
                                  exp.Parameter, exp.Placeholder, exp.Lock))
                or isinstance(node, exp.With) and node.args.get("recursive")
            ):
                raise QuerySafetyError("Query contains an unsupported SQL operation.")
            if isinstance(node, exp.Func):
                name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
                if name.lower() not in _AST_FUNCTIONS:
                    raise QuerySafetyError("Query uses an unsupported SQL function.")

        has_source = False
        for table in query.find_all(exp.Table):
            if table.catalog or table.db or not isinstance(table.this, exp.Identifier):
                raise QuerySafetyError("Only local business tables may be queried.")
        for scope in traverse_scope(query):
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    if source.name.lower() not in schema:
                        raise QuerySafetyError("Only local business tables may be queried.")
                    has_source = True
                elif not isinstance(source, Scope):
                    raise QuerySafetyError("Only local business tables may be queried.")
        if not has_source:
            raise QuerySafetyError("Query must read at least one business table.")

        # Resolve columns on a copy; do not change user-facing result aliases.
        qualify(query.copy(), dialect="sqlite", schema=schema)
        return query.sql(dialect="sqlite", comments=False)
    except (SqlglotError, RecursionError, TypeError):
        raise QuerySafetyError("Query could not be validated against the business schema.") from None


def execute_safe_query(
    sql: str,
    database_path: Path | None = None,
    *,
    max_rows: int | None = None,
    timeout_seconds: float = 2.0,
) -> QueryResult:
    """Run validated SQL with SQLite authorization, a row cap, and a deadline."""
    limit = settings.sql_max_rows if max_rows is None else max_rows
    if type(limit) is not int or not 1 <= limit <= _MAX_ROWS:
        raise QuerySafetyError("Invalid query row limit.")
    if (
        type(timeout_seconds) not in (int, float)
        or not 0 < timeout_seconds <= _MAX_SECONDS
        or not isfinite(timeout_seconds)
    ):
        raise QuerySafetyError("Invalid query timeout.")
    validated = validate_sql(sql)
    schema = _schema()
    deadline = monotonic() + timeout_seconds
    interrupted = False

    def authorize(action, arg1, arg2, database, source):
        if source is not None and source.lower() not in cte_names:
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and database in ("main", None):
            columns = schema.get((arg1 or "").lower())
            if columns is not None and ((arg2 or "").lower() in columns or not arg2):
                return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _SQLITE_FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def interrupt_expired():
        nonlocal interrupted
        interrupted = monotonic() >= deadline
        return int(interrupted)

    # SQLite reports CTE sources in the callback, as well as view/trigger names.
    # View names never enter this set unless explicitly defined in the query;
    # their underlying physical reads still have to pass schema authorization.
    cte_names = {
        cte.alias_or_name.lower()
        for cte in sqlglot.parse_one(validated, read="sqlite").find_all(exp.CTE)
    }
    try:
        with get_connection(database_path) as connection:
            connection.execute(f"PRAGMA busy_timeout = {int(timeout_seconds * 1000)}")
            connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 262144)
            connection.set_authorizer(authorize)
            connection.set_progress_handler(interrupt_expired, 100)
            cursor = connection.execute(
                f'SELECT * FROM ({validated}) AS "_enterpriseiq_bounded" LIMIT ?',
                (limit + 1,),
            )
            columns = tuple(description[0] for description in cursor.description)
            rows = []
            budget = _MAX_RESULT_BYTES
            for row in cursor:
                if interrupt_expired():
                    raise QuerySafetyError("Query exceeded its execution deadline.")
                if len(rows) == limit:
                    return QueryResult(columns, tuple(rows), True)
                budget -= sum(
                    64 + (4 * len(value) if isinstance(value, str)
                          else len(value) if isinstance(value, bytes) else 0)
                    for value in row
                )
                if budget < 0:
                    raise QuerySafetyError("Query result exceeded its size budget.")
                rows.append(tuple(row))
            if interrupt_expired():
                raise QuerySafetyError("Query exceeded its execution deadline.")
            return QueryResult(columns, tuple(rows), False)
    except sqlite3.Error:
        if interrupted:
            raise QuerySafetyError("Query exceeded its execution deadline.") from None
        raise QuerySafetyError("Query could not run against the business database.") from None
