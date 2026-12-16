from copy import deepcopy

import pytest

from src.data_engineering.config import load_dataset_config

from src.data_engineering.transactions import (
    TransactionGenerator,
)

from src.data_engineering.exporter import export_dataset

from src.data_engineering.reader import (
    DataValidationError,
    convert_value,
    read_dataset,
)

from src.data_engineering.validator import (
    validate_dataset,
    validate_raw_dataset,
)


@pytest.fixture(scope="module")
def config():
    return load_dataset_config().model_copy(
        update={"order_count": 500}
    )


@pytest.fixture(scope="module")
def original_dataset(config):
    return TransactionGenerator(
        config
    ).generate_full_dataset()


@pytest.fixture
def dataset(original_dataset):
    return deepcopy(original_dataset)


def test_integer_conversion():
    assert convert_value(
        "15000",
        "quantity",
        {"type": "INTEGER", "required": True},
    ) == 15000


def test_float_conversion():
    assert convert_value(
        "98.5",
        "reliability_score",
        {"type": "REAL", "required": True},
    ) == 98.5


def test_invalid_integer_rejected():
    with pytest.raises(DataValidationError):
        convert_value(
            "invalid",
            "quantity",
            {"type": "INTEGER", "required": True},
        )


def test_nonfinite_number_rejected():
    with pytest.raises(DataValidationError):
        convert_value(
            "NaN",
            "reliability_score",
            {"type": "REAL", "required": True},
        )


def test_missing_required_value_rejected():
    with pytest.raises(DataValidationError):
        convert_value(
            "",
            "customer_name",
            {"type": "TEXT", "required": True},
        )


def test_nullable_date_conversion():
    assert convert_value(
        "",
        "actual_delivery_date",
        {"type": "TEXT", "required": False},
    ) is None


def test_invalid_date_rejected():
    with pytest.raises(DataValidationError):
        convert_value(
            "2025-02-30",
            "order_date",
            {"type": "TEXT", "required": True},
        )


def test_valid_date_preserved():
    assert convert_value(
        "2025-12-31",
        "order_date",
        {"type": "TEXT", "required": True},
    ) == "2025-12-31"


def test_csv_roundtrip(
    tmp_path, original_dataset, config
):
    export_dataset(
        original_dataset,
        config,
        tmp_path,
    )

    restored, manifest = read_dataset(tmp_path)

    assert restored == original_dataset

    assert manifest["synthetic"] is True


def test_valid_dataset_passes(dataset, config):
    report = validate_dataset(dataset, config)

    assert report["status"] == "PASSED"
    assert report["failed_checks"] == 0
    assert report["total_violations"] == 0
    assert report["total_checks"] == 20


def test_duplicate_primary_key_rejected(
    dataset, config
):
    dataset["customers"].append(
        dict(dataset["customers"][0])
    )

    with pytest.raises(
        DataValidationError,
        match="Constraint violation in customers",
    ):
        validate_dataset(dataset, config)


def test_invalid_foreign_key_rejected(
    dataset, config
):
    dataset["orders"][0]["customer_id"] = 999999

    with pytest.raises(
        DataValidationError,
        match="Constraint violation in orders",
    ):
        validate_dataset(dataset, config)


def test_negative_inventory_rejected(
    dataset, config
):
    dataset["inventory"][0]["quantity_on_hand"] = -1

    with pytest.raises(
        DataValidationError,
        match="Constraint violation in inventory",
    ):
        validate_dataset(dataset, config)


def test_payment_mismatch_detected(dataset, config):
    dataset["payments"][0]["amount_paise"] += 100

    report = validate_dataset(dataset, config)

    assert report["status"] == "FAILED"

    assert (
        report["checks"]["payment_reconciliation"]
        == 1
    )


def test_customer_region_mismatch_detected(
    dataset, config
):
    dataset["orders"][0]["region"] = "Invalid Region"

    report = validate_dataset(dataset, config)

    assert (
        report["checks"]["customer_order_consistency"]
        == 1
    )


def test_duplicate_order_product_detected(
    dataset, config
):
    duplicate = dict(dataset["order_items"][0])

    duplicate["order_item_id"] = (
        max(
            item["order_item_id"]
            for item in dataset["order_items"]
        ) + 1
    )

    dataset["order_items"].append(duplicate)

    report = validate_dataset(dataset, config)

    assert (
        report["checks"]["duplicate_order_products"]
        == 1
    )


def test_missing_payment_detected(dataset, config):
    dataset["payments"].pop()

    report = validate_dataset(dataset, config)

    assert (
        report["checks"]["payment_reconciliation"]
        == 1
    )


def test_missing_shipment_detected(dataset, config):
    dataset["shipments"].pop()

    report = validate_dataset(dataset, config)

    assert report["checks"]["missing_shipments"] == 1


def test_invalid_order_lifecycle_detected(
    dataset, config
):
    completed = next(
        order for order in dataset["orders"]
        if order["status"] == "Completed"
    )

    completed["status"] = "Cancelled"

    report = validate_dataset(dataset, config)

    assert (
        report["checks"]["order_lifecycle_consistency"]
        == 1
    )


def test_excess_return_quantity_detected(
    dataset, config
):
    returned = dataset["returns"][0]

    item = next(
        item for item in dataset["order_items"]
        if item["order_item_id"]
        == returned["order_item_id"]
    )

    returned["quantity"] = item["quantity"] + 1

    report = validate_dataset(dataset, config)

    assert (
        report["checks"]["return_quantity_consistency"]
        == 1
    )


def test_incorrect_refund_detected(dataset, config):
    returned = next(
        row for row in dataset["returns"]
        if row["status"] == "Refunded"
    )

    returned["refund_amount_paise"] += 1

    report = validate_dataset(dataset, config)

    assert report["checks"]["refund_reconciliation"] == 1


def test_out_of_range_order_detected(dataset, config):
    dataset["orders"][0]["order_date"] = "2026-01-01"

    report = validate_dataset(dataset, config)

    assert report["checks"]["order_date_range"] == 1


def test_raw_dataset_validation(
    tmp_path, original_dataset, config
):
    export_dataset(
        original_dataset,
        config,
        tmp_path,
    )

    report = validate_raw_dataset(tmp_path)

    assert report["status"] == "PASSED"

    assert report["total_records"] == sum(
        len(records)
        for records in original_dataset.values()
    )
