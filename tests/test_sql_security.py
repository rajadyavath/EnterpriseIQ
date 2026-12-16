import pytest

from src.database.connection import get_connection, initialize_database
from src.security.sql import QueryResult, QuerySafetyError, execute_safe_query, validate_sql


@pytest.fixture
def database(tmp_path):
    target = initialize_database(tmp_path / "business.db")
    with get_connection(target, read_only=False) as db:
        db.executemany(
            "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)",
            [(1, "Alpha", "City", "North", "Consumer", "2024-01-01"),
             (2, "Beta", "City", "South", "Corporate", "2024-01-01")],
        )
        db.executemany(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?)",
            [(1, 1, "2024-01-01", "North", "Online", "Completed"),
             (2, 2, "2024-02-01", "South", "Retail", "Pending"),
             (3, 1, "2024-02-02", "North", "Online", "Completed")],
        )
        db.executemany(
            "INSERT INTO payments VALUES (?, ?, ?, ?, ?, ?)",
            [(1, 1, "2024-01-01", 23, "UPI", "Paid"),
             (2, 2, "2024-02-01", 50, "UPI", "Pending"),
             (3, 3, "2024-02-02", 12, "UPI", "Paid")],
        )
    return target


def test_join_aggregate_filters_and_aliases(database):
    sql = (
        "SELECT o.region, SUM(p.amount_paise) AS paid_paise "
        "FROM orders o JOIN payments p ON o.order_id=p.order_id "
        "WHERE p.status='Paid' GROUP BY o.region"
    )
    assert execute_safe_query(sql, database) == QueryResult(
        ("region", "paid_paise"), (("North", 35),), False
    )


def test_cte_and_monthly_aggregation(database):
    result = execute_safe_query(
        "WITH monthly AS (SELECT STRFTIME('%Y-%m', order_date) AS month FROM orders) "
        "SELECT month, COUNT(*) AS n FROM monthly GROUP BY month ORDER BY month",
        database,
    )
    assert result.rows == (("2024-01", 1), ("2024-02", 2))


def test_case_filters_and_whitespace(database):
    sql = "SELECT SUM(CASE WHEN region LIKE 'N%' THEN 1 ELSE 0 END) AS n FROM orders;"
    assert execute_safe_query(sql, database).rows == ((2,),)


def test_inner_limit_and_outer_cap(database):
    sql = "SELECT order_id FROM orders ORDER BY order_id DESC"
    assert execute_safe_query(sql, database, max_rows=2) == QueryResult(
        ("order_id",), ((3,), (2,)), True
    )
    assert execute_safe_query(sql + " LIMIT 1", database, max_rows=2) == QueryResult(
        ("order_id",), ((3,),), False
    )


def test_empty_result(database):
    result = execute_safe_query("SELECT region FROM orders WHERE order_id=99", database)
    assert result == QueryResult(("region",), (), False)


@pytest.mark.parametrize("sql", [
    "", "garbage", "SELECT 1", "SELECT * FROM missing_table",
    "SELECT missing_column FROM orders", "SELECT random() FROM orders",
    "SELECT COUNT(*) FROM main.orders", "SELECT region FROM orders; SELECT region FROM orders",
    "INSERT INTO categories VALUES (1, 'Placeholder')",
    "SELECT region FROM orders WHERE order_id = ?",
    "WITH RECURSIVE c AS (SELECT region FROM orders) SELECT region FROM c",
    "SELECT " + ", ".join("region" for _ in range(460)) + " FROM orders",
    " " * 8193,
])
def test_refuses_out_of_scope_sql(sql):
    with pytest.raises(QuerySafetyError):
        validate_sql(sql)


@pytest.mark.parametrize("options", [
    {"max_rows": 0}, {"max_rows": True}, {"max_rows": 10001},
    {"timeout_seconds": 0}, {"timeout_seconds": float("nan")},
    {"timeout_seconds": 11},
])
def test_refuses_invalid_execution_budget(database, options):
    with pytest.raises(QuerySafetyError, match="Invalid query"):
        execute_safe_query("SELECT region FROM orders", database, **options)


def test_deadline_interrupts_query(database, monkeypatch):
    from src.security import sql as security

    ticks = iter([0.0, 1.0])
    monkeypatch.setattr(security, "monotonic", lambda: next(ticks, 1.0))
    with pytest.raises(QuerySafetyError, match="deadline"):
        execute_safe_query(
            "SELECT COUNT(*) FROM orders a JOIN orders b ON a.region=b.region",
            database,
            timeout_seconds=0.5,
        )


def test_database_exceptions_use_public_error(tmp_path):
    with pytest.raises(QuerySafetyError) as error:
        execute_safe_query("SELECT COUNT(*) FROM orders", tmp_path / "missing.db")
    assert str(error.value) == "Query could not run against the business database."
    assert not (tmp_path / "missing.db").exists()


def test_sqlite_authorizer_defends_separately(database, monkeypatch):
    # Stub validation to exercise the authorizer policy in isolation.
    from src.security import sql as security

    monkeypatch.setattr(security, "validate_sql", lambda _sql: "SELECT random() FROM orders")
    with pytest.raises(QuerySafetyError, match="business database"):
        security.execute_safe_query("SELECT region FROM orders", database)


def test_comment_is_stripped():
    assert "note" not in validate_sql("SELECT /* note */ region FROM orders")

def test_result_size_cap_fails_closed(database, monkeypatch):
    from src.security import sql as security

    monkeypatch.setattr(security, "_MAX_RESULT_BYTES", 100)
    with pytest.raises(QuerySafetyError, match="size budget"):
        execute_safe_query("SELECT region, order_date FROM orders", database)
