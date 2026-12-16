import pytest

from src.data_engineering.config import load_dataset_config
from src.data_engineering.generator import SyntheticDataGenerator
from src.database.connection import (
    initialize_database,
    get_connection,
)


@pytest.fixture
def config():
    return load_dataset_config()


@pytest.fixture
def master_data(config):
    return SyntheticDataGenerator(config).generate_master_data()


def test_master_data_counts(config, master_data):
    assert len(master_data["customers"]) == config.customer_count
    assert len(master_data["categories"]) == len(config.categories)
    assert len(master_data["suppliers"]) == config.supplier_count
    assert len(master_data["products"]) == config.product_count
    assert len(master_data["warehouses"]) == config.warehouse_count

    assert len(master_data["inventory"]) == (
        config.product_count * config.warehouse_count
    )


def test_reproducible_generation(config):
    first = SyntheticDataGenerator(config).generate_master_data()
    second = SyntheticDataGenerator(config).generate_master_data()

    assert first == second


def test_repeated_generation(config):
    generator = SyntheticDataGenerator(config)

    first = generator.generate_master_data()
    second = generator.generate_master_data()

    assert first == second


def test_unique_primary_keys(master_data):
    keys = {
        "customers": "customer_id",
        "categories": "category_id",
        "suppliers": "supplier_id",
        "products": "product_id",
        "warehouses": "warehouse_id",
        "inventory": "inventory_id",
    }

    for table, key in keys.items():
        values = [row[key] for row in master_data[table]]

        assert len(values) == len(set(values))


def test_unique_product_skus(master_data):
    skus = [row["sku"] for row in master_data["products"]]

    assert len(skus) == len(set(skus))


def test_valid_product_references(master_data):
    categories = {
        row["category_id"]
        for row in master_data["categories"]
    }

    suppliers = {
        row["supplier_id"]
        for row in master_data["suppliers"]
    }

    for product in master_data["products"]:
        assert product["category_id"] in categories
        assert product["supplier_id"] in suppliers


def test_product_price_consistency(master_data):
    for product in master_data["products"]:
        assert product["unit_cost_paise"] > 0
        assert product["selling_price_paise"] > 0

        assert (
            product["unit_cost_paise"]
            < product["selling_price_paise"]
        )


def test_inventory_references(master_data):
    products = {
        row["product_id"]
        for row in master_data["products"]
    }

    warehouses = {
        row["warehouse_id"]
        for row in master_data["warehouses"]
    }

    pairs = set()

    for row in master_data["inventory"]:
        assert row["product_id"] in products
        assert row["warehouse_id"] in warehouses

        pair = (row["product_id"], row["warehouse_id"])

        assert pair not in pairs

        pairs.add(pair)


def test_inventory_quantities(master_data):
    for row in master_data["inventory"]:
        assert row["quantity_on_hand"] >= 0
        assert row["reorder_level"] > 0


def test_inventory_risk_patterns(master_data):
    inventory = master_data["inventory"]

    assert any(
        row["quantity_on_hand"] == 0
        for row in inventory
    )

    assert any(
        0 < row["quantity_on_hand"] < row["reorder_level"]
        for row in inventory
    )

    assert any(
        row["quantity_on_hand"] >= row["reorder_level"]
        for row in inventory
    )


def test_supplier_business_rules(master_data):
    for supplier in master_data["suppliers"]:
        assert 0 <= supplier["reliability_score"] <= 100
        assert supplier["lead_time_days"] >= 0


def test_regional_coverage(config, master_data):
    warehouse_regions = {
        row["region"]
        for row in master_data["warehouses"]
    }

    assert warehouse_regions == set(config.regions)


def test_all_categories_have_products(master_data):
    expected = {
        row["category_id"]
        for row in master_data["categories"]
    }

    actual = {
        row["category_id"]
        for row in master_data["products"]
    }

    assert actual == expected


def test_master_data_database_compatibility(
    tmp_path, master_data
):
    database = tmp_path / "master_data_test.db"

    initialize_database(database)

    with get_connection(
        database, read_only=False
    ) as connection:

        for table, records in master_data.items():
            columns = list(records[0].keys())

            column_sql = ", ".join(columns)

            placeholders = ", ".join(
                "?" for _ in columns
            )

            sql = (
                f"INSERT INTO {table} "
                f"({column_sql}) VALUES ({placeholders})"
            )

            values = [
                tuple(record[column] for column in columns)
                for record in records
            ]

            connection.executemany(sql, values)

    with get_connection(database) as connection:
        for table, records in master_data.items():
            count = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            assert count == len(records)

        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"

        assert connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall() == []
