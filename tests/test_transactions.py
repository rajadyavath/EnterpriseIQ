from collections import Counter, defaultdict
from datetime import date

import pytest

from src.data_engineering.config import load_dataset_config
from src.data_engineering.transactions import TransactionGenerator
from src.database.connection import (
    initialize_database,
    get_connection,
)


@pytest.fixture(scope="module")
def config():
    return load_dataset_config()


@pytest.fixture(scope="module")
def dataset(config):
    return TransactionGenerator(
        config
    ).generate_full_dataset()


def test_full_dataset_table_count(dataset):
    assert len(dataset) == 11


def test_transaction_counts(config, dataset):
    assert len(dataset["orders"]) == config.order_count
    assert len(dataset["payments"]) == config.order_count
    assert len(dataset["shipments"]) == config.order_count

    assert (
        config.order_count * config.min_items_per_order
        <= len(dataset["order_items"])
        <= config.order_count * config.max_items_per_order
    )


def test_transaction_reproducibility(config):
    generator = TransactionGenerator(config)

    first = generator.generate_full_dataset()
    second = generator.generate_full_dataset()

    assert first == second


def test_order_dates(config, dataset):
    for order in dataset["orders"]:
        day = date.fromisoformat(order["order_date"])

        assert config.start_date <= day <= config.end_date


def test_customer_references(dataset):
    customers = {
        row["customer_id"]: row
        for row in dataset["customers"]
    }

    for order in dataset["orders"]:
        customer = customers[order["customer_id"]]

        assert order["region"] == customer["region"]

        assert (
            customer["registration_date"]
            <= order["order_date"]
        )


def test_order_item_counts(config, dataset):
    counts = Counter(
        row["order_id"]
        for row in dataset["order_items"]
    )

    assert set(counts) == {
        row["order_id"]
        for row in dataset["orders"]
    }

    for count in counts.values():
        assert (
            config.min_items_per_order
            <= count
            <= config.max_items_per_order
        )


def test_no_duplicate_products_per_order(dataset):
    pairs = [
        (row["order_id"], row["product_id"])
        for row in dataset["order_items"]
    ]

    assert len(pairs) == len(set(pairs))


def test_order_item_financial_rules(dataset):
    products = {
        row["product_id"]: row
        for row in dataset["products"]
    }

    for item in dataset["order_items"]:
        product = products[item["product_id"]]

        assert item["quantity"] > 0

        assert (
            item["unit_price_paise"]
            == product["selling_price_paise"]
        )

        assert (
            item["unit_cost_paise"]
            == product["unit_cost_paise"]
        )

        gross = (
            item["quantity"] * item["unit_price_paise"]
        )

        assert 0 <= item["discount_paise"] <= gross


def test_payment_reconciliation(dataset):
    totals = defaultdict(int)

    for item in dataset["order_items"]:
        totals[item["order_id"]] += (
            item["quantity"] * item["unit_price_paise"]
            - item["discount_paise"]
        )

    for payment in dataset["payments"]:
        assert (
            payment["amount_paise"]
            == totals[payment["order_id"]]
        )


def test_one_payment_and_shipment_per_order(dataset):
    expected = {
        row["order_id"]
        for row in dataset["orders"]
    }

    for table in ("payments", "shipments"):
        ids = [
            row["order_id"]
            for row in dataset[table]
        ]

        assert len(ids) == len(set(ids))
        assert set(ids) == expected


def test_order_lifecycle_consistency(dataset):
    payments = {
        row["order_id"]: row
        for row in dataset["payments"]
    }

    shipments = {
        row["order_id"]: row
        for row in dataset["shipments"]
    }

    expected = {
        "Completed": ("Paid", "Delivered"),
        "Shipped": ("Paid", "In Transit"),
        "Cancelled": ("Failed", "Cancelled"),
    }

    for order in dataset["orders"]:
        payment = payments[order["order_id"]]
        shipment = shipments[order["order_id"]]

        if order["status"] == "Pending":
            assert payment["status"] in ("Pending", "Paid")
            assert shipment["status"] == "Pending"

        else:
            assert (
                payment["status"],
                shipment["status"],
            ) == expected[order["status"]]


def test_shipment_date_consistency(config, dataset):
    orders = {
        row["order_id"]: row
        for row in dataset["orders"]
    }

    for shipment in dataset["shipments"]:
        order = orders[shipment["order_id"]]

        assert (
            shipment["expected_delivery_date"]
            >= order["order_date"]
        )

        shipped = shipment["shipped_date"]
        delivered = shipment["actual_delivery_date"]

        if shipped is not None:
            assert order["order_date"] <= shipped
            assert shipped <= config.end_date.isoformat()

        if shipment["status"] == "Delivered":
            assert shipped is not None
            assert delivered is not None

            assert shipped <= delivered
            assert delivered <= config.end_date.isoformat()

        else:
            assert delivered is None

        if shipment["status"] in ("Pending", "Cancelled"):
            assert shipped is None


def test_return_quantity_and_refund(dataset):
    items = {
        row["order_item_id"]: row
        for row in dataset["order_items"]
    }

    seen = set()

    for returned in dataset["returns"]:
        item = items[returned["order_item_id"]]

        assert returned["order_item_id"] not in seen

        seen.add(returned["order_item_id"])

        assert 0 < returned["quantity"] <= item["quantity"]

        net_amount = (
            item["quantity"] * item["unit_price_paise"]
            - item["discount_paise"]
        )

        expected_refund = (
            net_amount * returned["quantity"]
            // item["quantity"]
        )

        if returned["status"] == "Refunded":
            assert (
                returned["refund_amount_paise"]
                == expected_refund
            )

        else:
            assert returned["refund_amount_paise"] == 0


def test_return_dates_and_completed_orders(config, dataset):
    items = {
        row["order_item_id"]: row
        for row in dataset["order_items"]
    }

    orders = {
        row["order_id"]: row
        for row in dataset["orders"]
    }

    shipments = {
        row["order_id"]: row
        for row in dataset["shipments"]
    }

    for returned in dataset["returns"]:
        item = items[returned["order_item_id"]]
        order = orders[item["order_id"]]
        shipment = shipments[item["order_id"]]

        assert order["status"] == "Completed"

        assert (
            shipment["actual_delivery_date"]
            < returned["return_date"]
            <= config.end_date.isoformat()
        )


def test_injected_demand_anomaly(dataset):
    monthly = Counter(
        row["order_date"][:7]
        for row in dataset["orders"]
    )

    july = monthly["2025-07"]
    august = monthly["2025-08"]
    september = monthly["2025-09"]

    assert july > 0
    assert september > 0

    assert august < july * 0.65
    assert august < september * 0.65


def test_full_database_compatibility(tmp_path, dataset):
    database = tmp_path / "full_dataset_test.db"

    initialize_database(database)

    with get_connection(
        database, read_only=False
    ) as connection:

        for table, records in dataset.items():
            if not records:
                continue

            columns = list(records[0])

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
        for table, records in dataset.items():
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
