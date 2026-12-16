import json

import pytest
from pydantic import ValidationError

from src.data_engineering.config import (
    DatasetConfig,
    load_dataset_config,
)


@pytest.fixture
def config_data():
    return load_dataset_config().model_dump(mode="json")


def test_dataset_configuration_loads():
    config = load_dataset_config()

    assert config.synthetic is True
    assert config.order_count == 15000
    assert config.random_seed == 42
    assert config.currency == "INR"


def test_invalid_date_range(config_data):
    config_data["end_date"] = "2023-01-01"

    with pytest.raises(ValidationError):
        DatasetConfig.model_validate(config_data)


def test_negative_customer_count(config_data):
    config_data["customer_count"] = -10

    with pytest.raises(ValidationError):
        DatasetConfig.model_validate(config_data)


def test_invalid_item_range(config_data):
    config_data["min_items_per_order"] = 10
    config_data["max_items_per_order"] = 2

    with pytest.raises(ValidationError):
        DatasetConfig.model_validate(config_data)


def test_duplicate_categories(config_data):
    config_data["categories"].append(
        config_data["categories"][0]
    )

    with pytest.raises(ValidationError):
        DatasetConfig.model_validate(config_data)


def test_insufficient_warehouses(config_data):
    config_data["warehouse_count"] = 1

    with pytest.raises(ValidationError):
        DatasetConfig.model_validate(config_data)


def test_insufficient_products(config_data):
    config_data["product_count"] = 2
    config_data["max_items_per_order"] = 2

    with pytest.raises(
        ValidationError,
        match="Product count must cover all categories",
    ):
        DatasetConfig.model_validate(config_data)


def test_synthetic_flag_required(config_data):
    config_data["synthetic"] = False

    with pytest.raises(ValidationError):
        DatasetConfig.model_validate(config_data)


def test_custom_configuration(tmp_path, config_data):
    config_data["order_count"] = 50

    path = tmp_path / "dataset.json"

    path.write_text(
        json.dumps(config_data),
        encoding="utf-8",
    )

    config = load_dataset_config(path)

    assert config.order_count == 50


def test_max_items_exceeds_product_count(config_data):
    config_data["max_items_per_order"] = (
        config_data["product_count"] + 1
    )

    with pytest.raises(
        ValidationError,
        match="Maximum items cannot exceed product count",
    ):
        DatasetConfig.model_validate(config_data)


def test_blank_category_rejected(config_data):
    config_data["categories"][0] = "   "

    with pytest.raises(
        ValidationError,
        match="Configuration values must not be blank",
    ):
        DatasetConfig.model_validate(config_data)
