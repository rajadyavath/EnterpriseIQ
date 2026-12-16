import json
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from src.config import PROJECT_ROOT


DATASET_CONFIG_PATH = (
    PROJECT_ROOT / "configs" / "dataset.json"
)


class DatasetConfig(BaseModel):
    """Validated configuration for synthetic data generation."""

    dataset_name: str
    dataset_version: str
    synthetic: Literal[True]

    random_seed: int
    currency: Literal["INR"]
    monetary_unit: Literal["paise"]

    start_date: date
    end_date: date

    customer_count: int = Field(gt=0)
    product_count: int = Field(gt=0)
    supplier_count: int = Field(gt=0)
    warehouse_count: int = Field(gt=0)
    order_count: int = Field(gt=0)

    min_items_per_order: int = Field(gt=0)
    max_items_per_order: int = Field(gt=0)

    regions: list[str] = Field(min_length=1)
    categories: list[str] = Field(min_length=1)

    customer_segments: list[
        Literal["Consumer", "Corporate", "Small Business"]
    ] = Field(min_length=1)

    sales_channels: list[
        Literal["Online", "Retail", "Marketplace"]
    ] = Field(min_length=1)

    payment_methods: list[
        Literal["UPI", "Card", "Net Banking", "Cash"]
    ] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_business_rules(self):
        if self.end_date < self.start_date:
            raise ValueError(
                "End date must not precede start date."
            )

        if self.min_items_per_order > self.max_items_per_order:
            raise ValueError(
                "Minimum items cannot exceed maximum items."
            )

        if self.max_items_per_order > self.product_count:
            raise ValueError(
                "Maximum items cannot exceed product count."
            )

        if self.product_count < len(self.categories):
            raise ValueError(
                "Product count must cover all categories."
            )

        if self.warehouse_count < len(self.regions):
            raise ValueError(
                "Warehouse count must cover all regions."
            )

        for values in (
            self.regions,
            self.categories,
            self.customer_segments,
            self.sales_channels,
            self.payment_methods,
        ):
            if len(values) != len(set(values)):
                raise ValueError(
                    "Configuration lists must not contain duplicates."
                )

            if any(not value.strip() for value in values):
                raise ValueError(
                    "Configuration values must not be blank."
                )

        return self


def load_dataset_config(
    path: Path = DATASET_CONFIG_PATH,
) -> DatasetConfig:
    """Load and validate the dataset configuration."""

    content = Path(path).read_text(encoding="utf-8")

    return DatasetConfig.model_validate(
        json.loads(content)
    )


if __name__ == "__main__":
    config = load_dataset_config()

    print("Dataset:", config.dataset_name)
    print("Version:", config.dataset_version)
    print("Synthetic:", config.synthetic)
    print("Random seed:", config.random_seed)
    print("Start date:", config.start_date)
    print("End date:", config.end_date)
    print("Customers:", config.customer_count)
    print("Products:", config.product_count)
    print("Suppliers:", config.supplier_count)
    print("Warehouses:", config.warehouse_count)
    print("Orders:", config.order_count)
    print("Categories:", len(config.categories))
    print("Regions:", len(config.regions))
    print("Configuration validation passed.")
