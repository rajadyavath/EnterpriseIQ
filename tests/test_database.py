import sqlite3

import pytest

from src.config import Settings
from src.database.connection import (
    get_connection,
    initialize_database,
    list_tables,
)


EXPECTED_TABLES = {
    "customers",
    "categories",
    "suppliers",
    "products",
    "warehouses",
    "inventory",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "returns",
}


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "test_enterprise.db"
    return initialize_database(path)


def test_database_creation(database):
    assert database.exists()


def test_all_required_tables_exist(database):
    assert set(list_tables(database)) == EXPECTED_TABLES


def test_database_initialization_is_repeatable(database):
    initialize_database(database)
    assert set(list_tables(database)) == EXPECTED_TABLES


def test_foreign_keys_enabled(database):
    with get_connection(database) as connection:
        result = connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()

        assert result[0] == 1


def test_read_only_connection_allows_select(database):
    with get_connection(database) as connection:
        result = connection.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()

        assert result[0] == 0


def test_read_only_connection_blocks_insert(database):
    with get_connection(database) as connection:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute(
                """
                INSERT INTO categories (
                    category_id, category_name
                )
                VALUES (1, 'Electronics')
                """
            )


def test_read_only_connection_blocks_delete(database):
    with get_connection(database) as connection:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute(
                "DELETE FROM customers"
            )


def test_writable_connection(database):
    with get_connection(
        database, read_only=False
    ) as connection:
        connection.execute(
            """
            INSERT INTO categories (
                category_id, category_name
            )
            VALUES (1, 'Electronics')
            """
        )

    with get_connection(database) as connection:
        result = connection.execute(
            "SELECT category_name FROM categories"
        ).fetchone()

        assert result[0] == "Electronics"


def test_invalid_foreign_key_rejected(database):
    with pytest.raises(sqlite3.IntegrityError):
        with get_connection(
            database, read_only=False
        ) as connection:
            connection.execute(
                """
                INSERT INTO orders (
                    order_id,
                    customer_id,
                    order_date,
                    region,
                    sales_channel,
                    status
                )
                VALUES (
                    1, 99999, '2025-01-01',
                    'South', 'Online', 'Completed'
                )
                """
            )


def test_invalid_inventory_quantity_rejected(database):
    with get_connection(
        database, read_only=False
    ) as connection:
        connection.execute(
            "INSERT INTO categories VALUES (1, 'Electronics')"
        )

        connection.execute(
            "INSERT INTO suppliers VALUES (1, 'Supplier A', 'Hyderabad', 5, 95)"
        )

        connection.execute(
            "INSERT INTO products VALUES (1, 'SKU001', 'Test Product', 1, 1, 5000, 10000, 1)"
        )

        connection.execute(
            "INSERT INTO warehouses VALUES (1, 'Warehouse A', 'Hyderabad', 'South')"
        )

        connection.execute(
            "INSERT INTO inventory VALUES (1, 1, 1, 10, 5, '2025-12-31')"
        )

        with pytest.raises(
            sqlite3.IntegrityError,
            match="CHECK constraint failed",
        ):
            connection.execute(
                "UPDATE inventory SET quantity_on_hand = -10 WHERE inventory_id = 1"
            )

        result = connection.execute(
            "SELECT quantity_on_hand FROM inventory WHERE inventory_id = 1"
        ).fetchone()

        assert result[0] == 10


def test_configuration_defaults():
    config = Settings(
        _env_file=None,
        app_name="EnterpriseIQ",
        ollama_model="gemma2:2b",
        sql_max_rows=1000,
    )

    assert config.app_name == "EnterpriseIQ"
    assert config.ollama_model == "gemma2:2b"
    assert config.sql_max_rows == 1000
    assert config.resolved_database_path.is_absolute()
