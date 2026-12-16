import csv
import hashlib
import json
import sqlite3
from pathlib import Path

from src.config import PROJECT_ROOT
from src.database.connection import SCHEMA_PATH

from src.data_engineering.config import (
    DatasetConfig,
    load_dataset_config,
)

from src.data_engineering.transactions import (
    TransactionGenerator,
)


RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"

TABLE_ORDER = (
    "categories",
    "customers",
    "suppliers",
    "products",
    "warehouses",
    "inventory",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "returns",
)


def get_table_columns() -> dict[str, list[str]]:
    """Read authoritative column names from the SQL schema."""

    connection = sqlite3.connect(":memory:")

    try:
        connection.executescript(
            SCHEMA_PATH.read_text(encoding="utf-8")
        )

        return {
            table: [
                row[1]
                for row in connection.execute(
                    f'PRAGMA table_info("{table}")'
                )
            ]
            for table in TABLE_ORDER
        }

    finally:
        connection.close()


def calculate_sha256(path: Path) -> str:
    """Calculate a file checksum without loading it all into memory."""

    digest = hashlib.sha256()

    with Path(path).open("rb") as file:
        for chunk in iter(
            lambda: file.read(65536), b""
        ):
            digest.update(chunk)

    return digest.hexdigest()


def write_csv(
    path: Path,
    records: list[dict],
    columns: list[str],
) -> None:
    """Write records using the authoritative database columns."""

    expected = set(columns)

    for index, record in enumerate(records, start=1):
        if set(record) != expected:
            raise ValueError(
                f"Invalid columns in {path.name}, row {index}"
            )

    with path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns,
            lineterminator="\n",
        )

        writer.writeheader()
        writer.writerows(records)


def export_dataset(
    dataset: dict[str, list[dict]],
    config: DatasetConfig,
    output_dir: Path = RAW_DATA_DIR,
) -> dict:
    """Export all enterprise tables and their metadata."""

    if set(dataset) != set(TABLE_ORDER):
        raise ValueError(
            "Dataset must contain all required enterprise tables."
        )

    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    columns = get_table_columns()

    manifest = {
        "dataset_name": config.dataset_name,
        "dataset_version": config.dataset_version,
        "synthetic": config.synthetic,
        "random_seed": config.random_seed,
        "currency": config.currency,
        "monetary_unit": config.monetary_unit,
        "start_date": config.start_date.isoformat(),
        "end_date": config.end_date.isoformat(),
        "configuration": config.model_dump(mode="json"),
        "table_count": len(TABLE_ORDER),
        "total_records": 0,
        "null_encoding": "empty CSV field",
        "tables": {},
    }

    for table in TABLE_ORDER:
        records = dataset[table]

        path = output_dir / f"{table}.csv"

        write_csv(
            path,
            records,
            columns[table],
        )

        manifest["tables"][table] = {
            "filename": path.name,
            "record_count": len(records),
            "columns": columns[table],
            "size_bytes": path.stat().st_size,
            "sha256": calculate_sha256(path),
        }

        manifest["total_records"] += len(records)

    manifest_path = output_dir / "manifest.json"

    manifest_path.write_text(
        json.dumps(manifest, indent=4) + "\n",
        encoding="utf-8",
    )

    return manifest


def verify_export(
    output_dir: Path = RAW_DATA_DIR,
) -> dict:
    """Verify file presence, checksums, headers and record counts."""

    output_dir = Path(output_dir)

    manifest_path = output_dir / "manifest.json"

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    if set(manifest["tables"]) != set(TABLE_ORDER):
        raise ValueError("Manifest table mismatch.")

    if manifest["table_count"] != len(TABLE_ORDER):
        raise ValueError("Manifest table count mismatch.")

    columns = get_table_columns()

    total_records = 0

    for table in TABLE_ORDER:
        metadata = manifest["tables"][table]

        expected_filename = f"{table}.csv"

        if metadata["filename"] != expected_filename:
            raise ValueError(
                f"Invalid filename for {table}"
            )

        path = output_dir / expected_filename

        if not path.is_file():
            raise FileNotFoundError(
                f"Missing CSV file: {path}"
            )

        if calculate_sha256(path) != metadata["sha256"]:
            raise ValueError(
                f"Checksum mismatch: {table}"
            )

        if path.stat().st_size != metadata["size_bytes"]:
            raise ValueError(
                f"File size mismatch: {table}"
            )

        with path.open(
            "r",
            encoding="utf-8",
            newline="",
        ) as file:

            reader = csv.reader(file)

            header = next(reader, None)

            if (
                header != columns[table]
                or header != metadata["columns"]
            ):
                raise ValueError(
                    f"Header mismatch: {table}"
                )

            count = 0

            for row in reader:
                if len(row) != len(header):
                    raise ValueError(
                        f"Invalid row width: {table}"
                    )

                count += 1

        if count != metadata["record_count"]:
            raise ValueError(
                f"Record count mismatch: {table}"
            )

        total_records += count

    if total_records != manifest["total_records"]:
        raise ValueError(
            "Total record count mismatch."
        )

    return manifest


if __name__ == "__main__":
    config = load_dataset_config()

    dataset = TransactionGenerator(
        config
    ).generate_full_dataset()

    manifest = export_dataset(
        dataset,
        config,
    )

    verified = verify_export()

    print("===== CSV EXPORT COMPLETED =====")

    for table, metadata in verified["tables"].items():
        print(
            f"{metadata['filename']}: "
            f"{metadata['record_count']:,} records | "
            f"{metadata['size_bytes']:,} bytes"
        )

    total_bytes = sum(
        item["size_bytes"]
        for item in verified["tables"].values()
    )

    print("\nTotal tables:", verified["table_count"])

    print(
        "Total records:",
        f"{verified['total_records']:,}"
    )

    print(
        "Total CSV size:",
        f"{total_bytes / (1024 * 1024):.2f} MiB"
    )

    print("Output directory:", RAW_DATA_DIR)
    print("Manifest created successfully.")
    print("All CSV integrity checks passed.")
