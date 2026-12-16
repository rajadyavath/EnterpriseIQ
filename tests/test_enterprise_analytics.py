import json
import calendar
from datetime import date, datetime

import pytest

from src.analytics.business import get_kpis, get_order_anomalies, main
from src.database.connection import get_connection, initialize_database


@pytest.fixture
def database(tmp_path):
    return initialize_database(tmp_path / "analytics.db")


def _customer(connection):
    connection.execute(
        "INSERT INTO customers VALUES (1, 'Example', 'City', 'South', 'Consumer', '2023-01-01')"
    )


def _seed_kpis(database):
    with get_connection(database, read_only=False) as conn:
        _customer(conn)
        conn.execute("INSERT INTO categories VALUES (1, 'Fitness')")
        conn.execute("INSERT INTO suppliers VALUES (1, 'Supplier', 'City', 1, 90)")
        conn.execute("INSERT INTO products VALUES (1, 'SKU', 'Product', 1, 1, 250, 500, 1)")
        conn.execute("INSERT INTO warehouses VALUES (1, 'Depot', 'City', 'South')")
        conn.execute("INSERT INTO inventory VALUES (1, 1, 1, 8, 8, '2024-06-01')")
        conn.executemany("INSERT INTO orders VALUES (?,1,?,'South','Online',?)", [
            (1, "2024-02-01", "Completed"),
            (2, "2024-02-02", "Cancelled"),
            (3, "2024-02-03", "Pending"),
            (4, "2024-03-01", "Completed"),
        ])
        conn.executemany("INSERT INTO order_items VALUES (?, ?, 1, ?, 500, 250, ?)", [
            (1, 1, 2, 100), (2, 1, 1, 0), (3, 2, 1, 0), (4, 3, 1, 0), (5, 4, 1, 0),
        ])
        conn.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, 'Card', ?)", [
            (1, 1, "2024-02-01", 1400, "Paid"),
            (2, 2, "2024-02-02", 500, "Failed"),
            (3, 3, "2024-02-03", 500, "Pending"),
            (4, 4, "2024-03-01", 500, "Paid"),
        ])
        conn.executemany("INSERT INTO shipments VALUES (?, ?, 1, ?, ?, ?, ?)", [
            (1, 1, "2024-02-01", "2024-02-04", "2024-02-04", "Delivered"),
            (2, 2, None, "2024-02-05", None, "Cancelled"),
            (3, 3, None, "2024-02-06", None, "Pending"),
            (4, 4, "2024-03-01", "2024-03-05", "2024-03-07", "Delivered"),
        ])
        conn.executemany("INSERT INTO returns VALUES (?, ?, '2024-04-01', 1, ?, 'Reason', ?)", [
            (1, 1, 450, "Refunded"), (2, 2, 0, "Requested"),
        ])


def test_kpis_money_and_shipments_are_not_duplicated(database):
    _seed_kpis(database)
    result = get_kpis(database, start_date="2024-02-01", end_date=date(2024, 2, 3))
    assert result == {
        "start_date": "2024-02-01", "end_date": "2024-02-03",
        "total_orders": 3, "completed_orders": 1, "cancelled_orders": 1,
        "distinct_customers": 1, "units_ordered": 5, "gross_order_paise": 2500,
        "discount_paise": 100, "booked_order_paise": 2400,
        "collected_paise": 1400, "refunded_paise": 450, "net_collected_paise": 950,
        "delivered_shipments": 1, "on_time_deliveries": 1, "on_time_delivery_rate": 1.0,
        "inventory_positions": 1, "low_stock_positions": 1,
    }
    assert get_kpis(database)["on_time_delivery_rate"] == 0.5


def test_period_without_deliveries_has_undefined_rate_and_current_inventory(database):
    _seed_kpis(database)
    result = get_kpis(database, start_date="2024-05-01")
    assert result["total_orders"] == result["collected_paise"] == result["net_collected_paise"] == 0
    assert result["delivered_shipments"] == 0
    assert result["on_time_delivery_rate"] is None
    assert result["inventory_positions"] == 1


@pytest.mark.parametrize("report", [get_kpis, get_order_anomalies])
@pytest.mark.parametrize("bad_date", ["20240101", "2024-02-31", "2024-1-01", "", datetime(2024, 1, 1)])
def test_reports_reject_noncanonical_dates(database, bad_date, report):
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        report(database, start_date=bad_date)


@pytest.mark.parametrize("report", [get_kpis, get_order_anomalies])
def test_reports_reject_reversed_range(database, report):
    with pytest.raises(ValueError, match="must not be after"):
        report(database, start_date="2024-02-01", end_date="2024-01-01")


def _seed_volumes(database, counts):
    with get_connection(database, read_only=False) as conn:
        _customer(conn)
        order_id = 1
        for month, count in enumerate(counts, 1):
            for row in range(count):
                day = calendar.monthrange(2024, month)[1] if month == len(counts) and row == count - 1 else 1
                conn.execute("INSERT INTO orders VALUES (?,1,?,'South','Online','Pending')",
                             (order_id, f"2024-{month:02d}-{day:02d}"))
                order_id += 1


def test_flags_both_directions_and_zero_fills_missing_month(database):
    _seed_volumes(database, [20, 20, 20, 80, 20, 0, 20, 21, 20])
    series = get_order_anomalies(database)["series"]
    flags = [(row["month"], row["order_count"], row["direction"])
             for row in series if row["anomaly"]]
    assert flags == [("2024-04", 80, "high"), ("2024-06", 0, "low")]
    assert all(row["eligible"] for row in series)
    assert series[7]["score"] > 0 and series[7]["anomaly"] is False


def test_partial_months_are_not_scored_and_short_history_abstains(database):
    _seed_volumes(database, [8, 8, 40, 8, 8])
    series = get_order_anomalies(database, start_date="2024-01-15", end_date="2024-05-20")["series"]
    assert [row["eligible"] for row in series] == [False, True, True, True, False]
    assert all(row["score"] is None and not row["anomaly"] for row in series)
    assert get_order_anomalies(database, start_date="2025-01-01")["series"] == []


def test_empty_database_has_no_series_and_zero_kpis(database):
    assert get_order_anomalies(database)["series"] == []
    assert get_kpis(database)["total_orders"] == 0


def test_cli_emits_json(database, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["business", "kpis", "--database", str(database)])
    main()
    assert json.loads(capsys.readouterr().out)["total_orders"] == 0


def test_cli_invalid_date_fails(database, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["business", "anomalies", "--database", str(database),
                                   "--start", "wrong"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "YYYY-MM-DD" in capsys.readouterr().err
