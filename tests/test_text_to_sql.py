import pytest

from src.database.connection import get_connection, initialize_database
from src.security.sql import QuerySafetyError
from src.text_to_sql.engine import answer_sql, generate_sql, month_context


class Stub:
    def __init__(self, output):
        self.output = output

    def generate(self, prompt, *, system, max_tokens):
        assert "orders(" in system and "paise" in system
        assert prompt
        return self.output


def test_named_month_ranges_handle_year_rollover_and_leap_february():
    context = month_context("Compare orders in December 2025 with February during February 2024")
    assert "2025-12-01 inclusive to 2026-01-01 exclusive" in context
    assert "2024-02-01 inclusive to 2024-03-01 exclusive" in context
    assert month_context("List overall sales") == ""


def test_valid_fenced_sql_executes_against_sqlite(tmp_path):
    db = initialize_database(tmp_path / "test.db")
    with get_connection(db, read_only=False) as c:
        c.execute("INSERT INTO categories VALUES (1, 'Example')")
    sql, result = answer_sql("How many categories are there?",
                             Stub("```sql\nSELECT COUNT(*) AS n FROM categories\n```"), db)
    assert "COUNT" in sql
    assert result.columns == ("n",)
    assert result.rows == ((1,),)


def test_explicit_abstention_and_length_rejection():
    assert generate_sql("What is the payroll?", Stub("UNANSWERABLE")) is None
    with pytest.raises(ValueError):
        generate_sql("x" * 1201, Stub("UNANSWERABLE"))


@pytest.mark.parametrize("reply", ["DELETE FROM orders", "Here is your query: SELECT order_id FROM orders",
                                  "SELECT imaginary_column FROM orders", "SELECT * FROM imaginary_table", "SELECT * FROM orders",
                                  "SELECT o.* FROM orders AS o",
                                  "SELECT order_id FROM orders; SELECT order_id FROM orders"])
def test_refuses_invalid_model_output(reply):
    with pytest.raises(QuerySafetyError):
        generate_sql("show data", Stub(reply))
