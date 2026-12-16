"""Load a verified EnterpriseIQ CSV snapshot into SQLite atomically."""

import argparse
import sqlite3
from pathlib import Path

from src.config import settings
from src.database.connection import SCHEMA_PATH, get_connection
from src.data_engineering.config import DatasetConfig
from src.data_engineering.exporter import RAW_DATA_DIR, TABLE_ORDER
from src.data_engineering.reader import DataValidationError, read_dataset
from src.data_engineering.validator import insert_records, validate_dataset


def ingest_snapshot(
    raw_dir: Path = RAW_DATA_DIR,
    database_path: Path | None = None,
) -> dict:
    """Load one complete snapshot into an empty database, never replace rows."""
    dataset, manifest = read_dataset(raw_dir)
    config = DatasetConfig.model_validate(manifest["configuration"])
    quality = validate_dataset(dataset, config)
    if quality["status"] != "PASSED":
        failed = ", ".join(
            f"{name} ({count})"
            for name, count in quality["checks"].items()
            if count
        )
        raise DataValidationError(f"Source quality checks failed: {failed}")

    target = Path(database_path or settings.resolved_database_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    with get_connection(target, read_only=False) as connection:
        # executescript commits a pending transaction, so start it inside this
        # single script. The managed connection owns the only commit/rollback.
        # Its foreign-key setting is already on before BEGIN.
        connection.executescript("BEGIN IMMEDIATE;\n" + schema)
        for table in TABLE_ORDER:
            if connection.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone():
                raise DataValidationError(
                    f"Target database already contains data in {table}; "
                    "choose a new or empty database."
                )

        insert_records(connection, dataset)
        counts = {
            table: connection.execute(
                f'SELECT COUNT(*) FROM "{table}"'
            ).fetchone()[0]
            for table in TABLE_ORDER
        }
        for table, count in counts.items():
            if count != manifest["tables"][table]["record_count"]:
                raise DataValidationError(f"Target row count mismatch: {table}")

        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise DataValidationError("Target database failed foreign-key check")
        integrity = connection.execute("PRAGMA integrity_check").fetchall()
        if [row[0] for row in integrity] != ["ok"]:
            raise DataValidationError("Target database failed integrity check")

    return {
        "database_path": target,
        "table_counts": counts,
        "total_records": sum(counts.values()),
        "passed_quality_checks": quality["passed_checks"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DATA_DIR)
    parser.add_argument("--database", type=Path, help="Use a new or empty SQLite database")
    args = parser.parse_args()

    try:
        result = ingest_snapshot(args.raw_dir, args.database)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"Ingestion failed: {error}\n")

    for table, count in result["table_counts"].items():
        print(f"{table}: {count:,}")
    print(f"Committed {result['total_records']:,} records to {result['database_path']}")
    print(f"Source quality checks passed: {result['passed_quality_checks']}")


if __name__ == "__main__":
    main()
