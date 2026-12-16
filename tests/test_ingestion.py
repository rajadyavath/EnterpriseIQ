import pytest

from src.database.connection import get_connection, initialize_database, list_tables
from src.data_engineering.config import load_dataset_config
from src.data_engineering.exporter import TABLE_ORDER, export_dataset
from src.data_engineering import ingestion
from src.data_engineering.reader import DataValidationError
from src.data_engineering.transactions import TransactionGenerator


@pytest.fixture
def snapshot(tmp_path):
    config = load_dataset_config().model_copy(update={"order_count": 40})
    dataset = TransactionGenerator(config).generate_full_dataset()
    raw_dir = tmp_path / "raw"
    export_dataset(dataset, config, raw_dir)
    return raw_dir, dataset, config


def counts(path):
    with get_connection(path) as connection:
        return {
            table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            for table in TABLE_ORDER
        }


def test_ingests_all_tables_and_preserves_values(snapshot, tmp_path):
    raw_dir, dataset, _ = snapshot
    target = tmp_path / "new" / "enterprise.db"
    result = ingestion.ingest_snapshot(raw_dir, target)
    expected = {table: len(dataset[table]) for table in TABLE_ORDER}
    assert result == {
        "database_path": target.resolve(),
        "table_counts": expected,
        "total_records": sum(expected.values()),
        "passed_quality_checks": 20,
    }
    assert counts(target) == expected
    with get_connection(target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        for table in TABLE_ORDER:
            rows = connection.execute(f'SELECT * FROM "{table}" ORDER BY 1')
            assert [dict(row) for row in rows] == sorted(
                dataset[table],
                key=lambda record: record[next(iter(record))],
            )


def test_refuses_second_load_and_preserves_existing_snapshot(snapshot, tmp_path):
    raw_dir, _, _ = snapshot
    target = initialize_database(tmp_path / "enterprise.db")
    expected = ingestion.ingest_snapshot(raw_dir, target)["table_counts"]
    with get_connection(target, read_only=False) as connection:
        connection.execute("UPDATE customers SET customer_name = ? WHERE customer_id = 1",
                           ("Preserve this value",))
    with pytest.raises(DataValidationError, match="already contains data"):
        ingestion.ingest_snapshot(raw_dir, target)
    assert counts(target) == expected
    with get_connection(target) as connection:
        assert connection.execute(
            "SELECT customer_name FROM customers WHERE customer_id = 1"
        ).fetchone()[0] == "Preserve this value"


def test_invalid_export_does_not_create_target(snapshot, tmp_path):
    raw_dir, _, _ = snapshot
    target = tmp_path / "enterprise.db"
    with (raw_dir / "orders.csv").open("a", encoding="utf-8") as file:
        file.write("invalid\n")
    with pytest.raises(ValueError, match="mismatch"):
        ingestion.ingest_snapshot(raw_dir, target)
    assert not target.exists()


def test_fails_source_business_checks_before_creating_target(snapshot, tmp_path):
    raw_dir, dataset, config = snapshot
    target = tmp_path / "enterprise.db"
    dataset["payments"][0]["amount_paise"] += 1
    export_dataset(dataset, config, raw_dir)
    with pytest.raises(DataValidationError, match=r"payment_reconciliation \(1\)"):
        ingestion.ingest_snapshot(raw_dir, target)
    assert not target.exists()


@pytest.mark.parametrize("effect", ["abort", "ignore"])
def test_rolls_back_earlier_tables_if_target_rejects_payments(snapshot, tmp_path, effect):
    raw_dir, _, _ = snapshot
    target = initialize_database(tmp_path / "enterprise.db")
    action = {"abort": "ABORT, 'simulated insert failure'", "ignore": "IGNORE"}[effect]
    with get_connection(target, read_only=False) as connection:
        connection.execute(
            f"""CREATE TRIGGER test_failure BEFORE INSERT ON payments
                BEGIN SELECT RAISE({action}); END"""
        )
    with pytest.raises(DataValidationError, match="payments"):
        ingestion.ingest_snapshot(raw_dir, target)
    assert counts(target) == dict.fromkeys(TABLE_ORDER, 0)


def test_rolls_back_new_schema_and_rows_when_write_fails(snapshot, tmp_path, monkeypatch):
    raw_dir, _, _ = snapshot
    target = tmp_path / "enterprise.db"
    real_insert = ingestion.insert_records

    def fail_after_inserts(connection, records):
        real_insert(connection, records)
        assert connection.execute("SELECT COUNT(*) FROM orders").fetchone()[0] > 0
        raise RuntimeError("simulated late failure")

    monkeypatch.setattr(ingestion, "insert_records", fail_after_inserts)
    with pytest.raises(RuntimeError, match="simulated late failure"):
        ingestion.ingest_snapshot(raw_dir, target)
    assert list_tables(target) == []


def test_cli_reports_success(snapshot, tmp_path, monkeypatch, capsys):
    raw_dir, dataset, _ = snapshot
    target = tmp_path / "cli.db"
    monkeypatch.setattr("sys.argv", ["ingestion", "--raw-dir", str(raw_dir),
                                     "--database", str(target)])
    ingestion.main()
    assert target.is_file()
    assert f"Committed {sum(map(len, dataset.values())):,} records" in capsys.readouterr().out


def test_cli_reports_failed_load(snapshot, tmp_path, monkeypatch, capsys):
    raw_dir, _, _ = snapshot
    target = tmp_path / "cli.db"
    ingestion.ingest_snapshot(raw_dir, target)
    monkeypatch.setattr("sys.argv", ["ingestion", "--raw-dir", str(raw_dir),
                                     "--database", str(target)])
    with pytest.raises(SystemExit) as error:
        ingestion.main()
    assert error.value.code == 1
    assert "already contains data" in capsys.readouterr().err
