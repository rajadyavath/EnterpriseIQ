import csv
import math
import sqlite3

from datetime import date
from pathlib import Path

from src.database.connection import SCHEMA_PATH

from src.data_engineering.exporter import (
    RAW_DATA_DIR,
    TABLE_ORDER,
    verify_export,
)


class DataValidationError(ValueError):
    """Raised when enterprise data violates validation rules."""


def get_column_schema() -> dict:
    """Extract column types and constraints from SQLite schema."""

    connection = sqlite3.connect(":memory:")

    try:
        connection.executescript(
            SCHEMA_PATH.read_text(encoding="utf-8")
        )

        schema = {}

        for table in TABLE_ORDER:
            schema[table] = {}

            for row in connection.execute(
                f'PRAGMA table_info("{table}")'
            ):
                schema[table][row[1]] = {
                    "type": row[2].upper(),
                    "required": bool(row[3] or row[5]),
                }

        return schema

    finally:
        connection.close()


def convert_value(
    value: str,
    column: str,
    definition: dict,
):
    """Convert CSV values into validated Python values."""

    if not value.strip():
        if definition["required"]:
            raise DataValidationError(
                f"Required value missing: {column}"
            )

        return None

    try:
        column_type = definition["type"]

        if column_type == "INTEGER":
            return int(value)

        if column_type == "REAL":
            number = float(value)

            if not math.isfinite(number):
                raise ValueError("Non-finite number")

            return number

        if (
            column.endswith("_date")
            or column == "last_updated"
        ):
            parsed = date.fromisoformat(value)

            if parsed.isoformat() != value:
                raise ValueError("Non-canonical date")

            return value

        if column_type == "TEXT":
            return value

        raise ValueError(
            f"Unsupported column type: {column_type}"
        )

    except ValueError as error:
        raise DataValidationError(
            f"Invalid value for {column}: {value!r}"
        ) from error


def read_dataset(
    raw_dir: Path = RAW_DATA_DIR,
) -> tuple[dict, dict]:
    """Read verified CSV files with strict type conversion."""

    raw_dir = Path(raw_dir)

    manifest = verify_export(raw_dir)

    schema = get_column_schema()

    dataset = {}

    for table in TABLE_ORDER:
        records = []

        path = raw_dir / f"{table}.csv"

        with path.open(
            encoding="utf-8",
            newline="",
        ) as file:

            reader = csv.DictReader(file)

            for row_number, row in enumerate(
                reader, start=2
            ):
                try:
                    record = {
                        column: convert_value(
                            row[column],
                            column,
                            definition,
                        )
                        for column, definition
                        in schema[table].items()
                    }

                except DataValidationError as error:
                    raise DataValidationError(
                        f"{table}.csv row {row_number}: "
                        f"{error}"
                    ) from error

                records.append(record)

        dataset[table] = records

    return dataset, manifest


if __name__ == "__main__":
    dataset, manifest = read_dataset()

    print("===== TYPED DATASET READER =====")

    for table, records in dataset.items():
        print(f"{table}: {len(records):,}")

    print("\nTotal records:", manifest["total_records"])

    print("\nSample order item:")
    print(dataset["order_items"][0])

    print("\nColumn data types:")

    for column, value in dataset["order_items"][0].items():
        print(column, ":", type(value).__name__)

    print("\nTyped CSV reading completed.")
