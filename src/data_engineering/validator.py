import json
import sqlite3

from pathlib import Path

from src.database.connection import SCHEMA_PATH

from src.data_engineering.config import DatasetConfig

from src.data_engineering.exporter import (
    RAW_DATA_DIR,
    TABLE_ORDER,
    get_table_columns,
)

from src.data_engineering.reader import (
    DataValidationError,
    read_dataset,
)


BUSINESS_RULES = {
    "customer_order_consistency": """
        SELECT COUNT(*)
        FROM orders o
        JOIN customers c USING (customer_id)
        WHERE o.region != c.region
           OR o.order_date < c.registration_date
    """,

    "duplicate_order_products": """
        SELECT COUNT(*) FROM (
            SELECT order_id, product_id
            FROM order_items
            GROUP BY order_id, product_id
            HAVING COUNT(*) > 1
        )
    """,

    "orders_without_items": """
        SELECT COUNT(*)
        FROM orders o
        WHERE NOT EXISTS (
            SELECT 1 FROM order_items i
            WHERE i.order_id = o.order_id
        )
    """,

    "payment_reconciliation": """
        SELECT COUNT(*)
        FROM orders o
        LEFT JOIN payments p USING (order_id)
        LEFT JOIN (
            SELECT order_id,
                   SUM(
                       quantity * unit_price_paise
                       - discount_paise
                   ) AS total
            FROM order_items
            GROUP BY order_id
        ) i USING (order_id)
        WHERE p.payment_id IS NULL
           OR i.total IS NULL
           OR p.amount_paise != i.total
    """,

    "missing_shipments": """
        SELECT COUNT(*)
        FROM orders o
        LEFT JOIN shipments s USING (order_id)
        WHERE s.shipment_id IS NULL
    """,

    "order_lifecycle_consistency": """
        SELECT COUNT(*)
        FROM orders o
        JOIN payments p USING (order_id)
        JOIN shipments s USING (order_id)
        WHERE NOT (
            (o.status = 'Completed'
             AND p.status = 'Paid'
             AND s.status = 'Delivered')
            OR
            (o.status = 'Shipped'
             AND p.status = 'Paid'
             AND s.status = 'In Transit')
            OR
            (o.status = 'Cancelled'
             AND p.status = 'Failed'
             AND s.status = 'Cancelled')
            OR
            (o.status = 'Pending'
             AND p.status IN ('Pending', 'Paid')
             AND s.status = 'Pending')
        )
    """,

    "payment_date_consistency": """
        SELECT COUNT(*)
        FROM payments p
        JOIN orders o USING (order_id)
        WHERE p.payment_date < o.order_date
    """,

    "shipment_date_consistency": """
        SELECT COUNT(*)
        FROM shipments s
        JOIN orders o USING (order_id)
        WHERE s.expected_delivery_date < o.order_date
           OR s.shipped_date < o.order_date
           OR s.actual_delivery_date < s.shipped_date
           OR (
               s.status = 'Delivered'
               AND (
                   s.shipped_date IS NULL
                   OR s.actual_delivery_date IS NULL
               )
           )
           OR (
               s.status = 'In Transit'
               AND s.shipped_date IS NULL
           )
           OR (
               s.status != 'Delivered'
               AND s.actual_delivery_date IS NOT NULL
           )
           OR (
               s.status IN ('Pending', 'Cancelled')
               AND s.shipped_date IS NOT NULL
           )
    """,

    "return_quantity_consistency": """
        SELECT COUNT(*)
        FROM returns r
        JOIN order_items i USING (order_item_id)
        WHERE r.quantity > i.quantity
    """,

    "refund_reconciliation": """
        SELECT COUNT(*)
        FROM returns r
        JOIN order_items i USING (order_item_id)
        WHERE (
            r.status = 'Refunded'
            AND r.refund_amount_paise != (
                (i.quantity * i.unit_price_paise
                 - i.discount_paise)
                * r.quantity / i.quantity
            )
        )
        OR (
            r.status != 'Refunded'
            AND r.refund_amount_paise != 0
        )
    """,

    "return_lifecycle_consistency": """
        SELECT COUNT(*)
        FROM returns r
        JOIN order_items i USING (order_item_id)
        JOIN orders o USING (order_id)
        JOIN shipments s USING (order_id)
        WHERE o.status != 'Completed'
           OR s.actual_delivery_date IS NULL
           OR r.return_date <= s.actual_delivery_date
    """,

    "product_price_consistency": """
        SELECT COUNT(*)
        FROM products
        WHERE selling_price_paise < unit_cost_paise
    """,

    "warehouse_region_consistency": """
        SELECT COUNT(*)
        FROM shipments s
        JOIN orders o USING (order_id)
        JOIN warehouses w USING (warehouse_id)
        WHERE o.region != w.region
    """,
}


def insert_records(
    connection: sqlite3.Connection,
    dataset: dict,
) -> None:
    """Insert tables in foreign-key dependency order."""

    if set(dataset) != set(TABLE_ORDER):
        raise DataValidationError("Dataset table mismatch")

    table_columns = get_table_columns()

    for table in TABLE_ORDER:
        columns = table_columns[table]

        column_sql = ", ".join(
            f'"{column}"' for column in columns
        )

        placeholders = ", ".join(
            "?" for _ in columns
        )

        sql = (
            f'INSERT INTO "{table}" '
            f'({column_sql}) VALUES ({placeholders})'
        )

        def values():
            for record in dataset[table]:
                if set(record) != set(columns):
                    raise DataValidationError(
                        f"Invalid columns: {table}"
                    )

                yield tuple(
                    record[column] for column in columns
                )

        try:
            connection.executemany(sql, values())

        except sqlite3.IntegrityError as error:
            raise DataValidationError(
                f"Constraint violation in {table}: {error}"
            ) from error


def validate_dataset(
    dataset: dict,
    config: DatasetConfig,
) -> dict:
    """Validate relational and business data quality."""

    connection = sqlite3.connect(":memory:")

    checks = {}

    try:
        connection.execute("PRAGMA foreign_keys = ON")

        connection.executescript(
            SCHEMA_PATH.read_text(encoding="utf-8")
        )

        insert_records(connection, dataset)

        checks["database_constraints"] = 0

        checks["foreign_key_integrity"] = len(
            connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
        )

        checks["database_integrity"] = int(
            connection.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0] != "ok"
        )

        for name, sql in BUSINESS_RULES.items():
            checks[name] = connection.execute(
                sql
            ).fetchone()[0]

        expected_counts = {
            "categories": len(config.categories),
            "customers": config.customer_count,
            "suppliers": config.supplier_count,
            "products": config.product_count,
            "warehouses": config.warehouse_count,
            "inventory": (
                config.product_count
                * config.warehouse_count
            ),
            "orders": config.order_count,
            "payments": config.order_count,
            "shipments": config.order_count,
        }

        checks["configured_record_counts"] = sum(
            len(dataset[table]) != expected
            for table, expected
            in expected_counts.items()
        )

        checks["order_item_count_limits"] = (
            connection.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT order_id
                    FROM order_items
                    GROUP BY order_id
                    HAVING COUNT(*) < ?
                        OR COUNT(*) > ?
                )
                """,
                (
                    config.min_items_per_order,
                    config.max_items_per_order,
                ),
            ).fetchone()[0]
        )

        start = config.start_date.isoformat()
        end = config.end_date.isoformat()

        checks["order_date_range"] = (
            connection.execute(
                """
                SELECT COUNT(*) FROM orders
                WHERE order_date < ?
                   OR order_date > ?
                """,
                (start, end),
            ).fetchone()[0]
        )

        checks["future_transaction_dates"] = (
            connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM payments
                     WHERE payment_date > ?)
                    +
                    (SELECT COUNT(*) FROM shipments
                     WHERE shipped_date > ?
                        OR actual_delivery_date > ?)
                    +
                    (SELECT COUNT(*) FROM returns
                     WHERE return_date > ?)
                """,
                (end, end, end, end),
            ).fetchone()[0]
        )

        total_checks = len(checks)

        failed_checks = sum(
            violations > 0
            for violations in checks.values()
        )

        return {
            "dataset_name": config.dataset_name,
            "dataset_version": config.dataset_version,
            "synthetic": config.synthetic,
            "status": (
                "PASSED"
                if failed_checks == 0
                else "FAILED"
            ),
            "total_records": sum(
                len(records)
                for records in dataset.values()
            ),
            "total_checks": total_checks,
            "passed_checks": total_checks - failed_checks,
            "failed_checks": failed_checks,
            "total_violations": sum(checks.values()),
            "checks": checks,
        }

    finally:
        connection.close()


def validate_raw_dataset(
    raw_dir: Path = RAW_DATA_DIR,
) -> dict:
    """Validate exported data using its original configuration."""

    dataset, manifest = read_dataset(raw_dir)

    config = DatasetConfig.model_validate(
        manifest["configuration"]
    )

    return validate_dataset(dataset, config)


if __name__ == "__main__":
    report = validate_raw_dataset()

    print("===== ENTERPRISE DATA QUALITY REPORT =====")

    for name, violations in report["checks"].items():
        status = "PASS" if violations == 0 else "FAIL"

        print(
            f"[{status}] {name}: "
            f"{violations} violations"
        )

    print("\nTotal records:", report["total_records"])
    print("Total checks:", report["total_checks"])
    print("Passed checks:", report["passed_checks"])
    print("Failed checks:", report["failed_checks"])
    print("Total violations:", report["total_violations"])
    print("Overall status:", report["status"])

    report_path = RAW_DATA_DIR / "quality_report.json"

    report_path.write_text(
        json.dumps(report, indent=4) + "\n",
        encoding="utf-8",
    )

    print("\nQuality report:", report_path)

    if report["status"] != "PASSED":
        raise SystemExit(1)
