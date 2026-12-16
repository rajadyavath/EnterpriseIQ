import csv
import json

import pytest

from src.data_engineering.config import load_dataset_config

from src.data_engineering.transactions import (
    TransactionGenerator,
)

from src.data_engineering.exporter import (
    TABLE_ORDER,
    calculate_sha256,
    export_dataset,
    get_table_columns,
    verify_export,
    write_csv,
)


@pytest.fixture(scope="module")
def config():
    original = load_dataset_config()

    return original.model_copy(
        update={"order_count": 200}
    )


@pytest.fixture(scope="module")
def dataset(config):
    return TransactionGenerator(
        config
    ).generate_full_dataset()


@pytest.fixture
def exported(tmp_path, dataset, config):
    export_dataset(
        dataset,
        config,
        tmp_path,
    )

    return tmp_path


def test_all_csv_files_created(exported):
    for table in TABLE_ORDER:
        assert (
            exported / f"{table}.csv"
        ).is_file()

    assert (
        exported / "manifest.json"
    ).is_file()


def test_manifest_metadata(exported, config):
    manifest = json.loads(
        (exported / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    assert manifest["synthetic"] is True
    assert manifest["table_count"] == 11
    assert manifest["currency"] == "INR"
    assert manifest["random_seed"] == config.random_seed

    assert (
        manifest["configuration"]["order_count"]
        == 200
    )


def test_exported_record_counts(exported, dataset):
    manifest = verify_export(exported)

    for table, records in dataset.items():
        assert (
            manifest["tables"][table]["record_count"]
            == len(records)
        )

    assert manifest["total_records"] == sum(
        len(records)
        for records in dataset.values()
    )


def test_csv_headers_match_database(exported):
    columns = get_table_columns()

    for table in TABLE_ORDER:
        path = exported / f"{table}.csv"

        with path.open(
            encoding="utf-8",
            newline="",
        ) as file:

            header = next(csv.reader(file))

        assert header == columns[table]


def test_checksum_accuracy(exported):
    manifest = verify_export(exported)

    for table in TABLE_ORDER:
        path = exported / f"{table}.csv"

        assert (
            calculate_sha256(path)
            == manifest["tables"][table]["sha256"]
        )


def test_missing_csv_detected(exported):
    (exported / "orders.csv").unlink()

    with pytest.raises(FileNotFoundError):
        verify_export(exported)


def test_corrupted_csv_detected(exported):
    path = exported / "orders.csv"

    with path.open(
        "a",
        encoding="utf-8",
    ) as file:

        file.write("corrupted,data\n")

    with pytest.raises(
        ValueError,
        match="Checksum mismatch",
    ):
        verify_export(exported)


def test_manifest_count_mismatch_detected(exported):
    path = exported / "manifest.json"

    manifest = json.loads(
        path.read_text(encoding="utf-8")
    )

    manifest["tables"]["orders"]["record_count"] += 1

    path.write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="Record count mismatch",
    ):
        verify_export(exported)


def test_reproducible_export(tmp_path, dataset, config):
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"

    first = export_dataset(
        dataset,
        config,
        first_dir,
    )

    second = export_dataset(
        dataset,
        config,
        second_dir,
    )

    assert first == second

    for table in TABLE_ORDER:
        filename = f"{table}.csv"

        assert (
            (first_dir / filename).read_bytes()
            == (second_dir / filename).read_bytes()
        )


def test_empty_table_preserves_headers(tmp_path):
    path = tmp_path / "empty.csv"

    write_csv(
        path,
        [],
        ["id", "name"],
    )

    with path.open(
        encoding="utf-8",
        newline="",
    ) as file:

        rows = list(csv.reader(file))

    assert rows == [["id", "name"]]


def test_invalid_record_columns_rejected(tmp_path):
    with pytest.raises(
        ValueError,
        match="Invalid columns",
    ):
        write_csv(
            tmp_path / "invalid.csv",
            [{"id": 1}],
            ["id", "name"],
        )


def test_incomplete_dataset_rejected(
    tmp_path, config, dataset
):
    incomplete = dict(dataset)

    incomplete.pop("orders")

    with pytest.raises(
        ValueError,
        match="all required enterprise tables",
    ):
        export_dataset(
            incomplete,
            config,
            tmp_path,
        )


def test_null_values_preserved_in_csv(tmp_path):
    path = tmp_path / "nullable.csv"

    write_csv(
        path,
        [{"id": 1, "delivery_date": None}],
        ["id", "delivery_date"],
    )

    with path.open(
        encoding="utf-8",
        newline="",
    ) as file:

        row = next(csv.DictReader(file))

    assert row["id"] == "1"
    assert row["delivery_date"] == ""
