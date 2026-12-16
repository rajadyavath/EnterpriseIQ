"""Read-only operational KPIs and monthly order-volume anomaly detection."""

import argparse
import calendar
import json
import math
from datetime import date
from pathlib import Path
from statistics import median

from src.database.connection import get_connection


_KPI_SQL = """
WITH cohort AS (
    SELECT order_id, customer_id, status
    FROM orders
    WHERE order_date BETWEEN COALESCE(:start_date, '0001-01-01')
                         AND COALESCE(:end_date, '9999-12-31')
), order_totals AS (
    SELECT COUNT(*) AS total_orders,
           COUNT(CASE WHEN status = 'Completed' THEN 1 END) AS completed_orders,
           COUNT(CASE WHEN status = 'Cancelled' THEN 1 END) AS cancelled_orders,
           COUNT(DISTINCT customer_id) AS distinct_customers
    FROM cohort
), item_totals AS (
    SELECT COALESCE(SUM(i.quantity), 0) AS units_ordered,
           COALESCE(SUM(i.quantity * i.unit_price_paise), 0) AS gross_order_paise,
           COALESCE(SUM(i.discount_paise), 0) AS discount_paise
    FROM cohort AS o JOIN order_items AS i USING (order_id)
), cash_totals AS (
    SELECT COALESCE(SUM(p.amount_paise), 0) AS collected_paise
    FROM cohort AS o JOIN payments AS p USING (order_id)
    WHERE p.status = 'Paid'
), refund_totals AS (
    SELECT COALESCE(SUM(r.refund_amount_paise), 0) AS refunded_paise
    FROM cohort AS o
    JOIN order_items AS i USING (order_id)
    JOIN returns AS r USING (order_item_id)
    WHERE r.status = 'Refunded'
), delivery_totals AS (
    SELECT COUNT(*) AS delivered_shipments,
           COUNT(CASE WHEN s.actual_delivery_date <= s.expected_delivery_date
                      THEN 1 END) AS on_time_deliveries
    FROM cohort AS o JOIN shipments AS s USING (order_id)
    WHERE s.status = 'Delivered' AND s.actual_delivery_date IS NOT NULL
), inventory_totals AS (
    SELECT COUNT(*) AS inventory_positions,
           COUNT(CASE WHEN quantity_on_hand <= reorder_level
                      THEN 1 END) AS low_stock_positions
    FROM inventory
)
SELECT *
FROM order_totals CROSS JOIN item_totals CROSS JOIN cash_totals
CROSS JOIN refund_totals CROSS JOIN delivery_totals CROSS JOIN inventory_totals
"""


def _parse_date(value: date | str | None) -> date | None:
    if value is None or type(value) is date:
        return value
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if value == parsed.isoformat():
                return parsed
    raise ValueError("Dates must use YYYY-MM-DD")


def _period(start_date: date | str | None, end_date: date | str | None) -> tuple:
    start, end = _parse_date(start_date), _parse_date(end_date)
    if start is not None and end is not None and start > end:
        raise ValueError("start_date must not be after end_date")
    return start, end


def _period_fields(start: date | None, end: date | None) -> dict:
    return {
        "start_date": start.isoformat() if start else None,
        "end_date": end.isoformat() if end else None,
    }


def get_kpis(
    database_path: Path | None = None,
    *,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
) -> dict:
    """Return cohort KPIs with integer paise; inventory is a current snapshot."""
    start, end = _period(start_date, end_date)
    result = _period_fields(start, end)
    with get_connection(database_path) as connection:
        result.update(dict(connection.execute(_KPI_SQL, result).fetchone()))
    result["booked_order_paise"] = result["gross_order_paise"] - result["discount_paise"]
    result["net_collected_paise"] = result["collected_paise"] - result["refunded_paise"]
    deliveries = result["delivered_shipments"]
    result["on_time_delivery_rate"] = result["on_time_deliveries"] / deliveries if deliveries else None
    return result


def _month_starts(first: date, last: date):
    month = first.replace(day=1)
    limit = last.replace(day=1)
    while month <= limit:
        yield month
        if month == limit:
            break
        if month.month == 12:
            month = date(month.year + 1, 1, 1)
        else:
            month = date(month.year, month.month + 1, 1)


def _flag_volume(series: list[dict]) -> None:
    eligible = [row for row in series if row["eligible"]]
    for row in eligible:
        # Exclude the month being scored so a spike/dip cannot mask itself.
        peers = [other["order_count"] for other in eligible if other is not row]
        if len(peers) < 6:
            continue
        center = median(peers)
        mad = median(abs(count - center) for count in peers)
        # A count-scale floor suppresses tiny deviations from flat histories.
        scale = max(1.4826 * mad, math.sqrt(max(center, 1)))
        delta = row["order_count"] - center
        score = delta / scale
        row["baseline_order_count"] = center
        row["score"] = round(score, 3)
        row["anomaly"] = abs(score) >= 3.5 and abs(delta) >= max(3, 0.25 * center)
        if row["anomaly"]:
            row["direction"] = "low" if delta < 0 else "high"


def get_order_anomalies(
    database_path: Path | None = None,
    *,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
) -> dict:
    """Score complete calendar months; missing interior months count as zero."""
    start, end = _period(start_date, end_date)
    result = {**_period_fields(start, end), "series": []}
    with get_connection(database_path) as connection:
        connection.execute("BEGIN")
        first, last = connection.execute(
            "SELECT MIN(order_date), MAX(order_date) FROM orders"
        ).fetchone()
        if first is None:
            return result
        observed_start, observed_end = date.fromisoformat(first), date.fromisoformat(last)
        first = max(start or observed_start, observed_start)
        last = min(end or observed_end, observed_end)
        if first > last:
            return result
        counts = dict(connection.execute(
            """
            SELECT SUBSTR(order_date, 1, 7) AS month, COUNT(*)
            FROM orders WHERE order_date BETWEEN ? AND ?
            GROUP BY month
            """,
            (first.isoformat(), last.isoformat()),
        ).fetchall())

    for month in _month_starts(first, last):
        key = month.isoformat()[:7]
        last_day = calendar.monthrange(month.year, month.month)[1]
        result["series"].append({
            "month": key,
            "order_count": counts.get(key, 0),
            "eligible": month >= first and month.replace(day=last_day) <= last,
            "baseline_order_count": None,
            "score": None,
            "anomaly": False,
            "direction": None,
        })
    _flag_volume(result["series"])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", choices=("kpis", "anomalies"))
    parser.add_argument("--database", type=Path)
    parser.add_argument("--start")
    parser.add_argument("--end")
    args = parser.parse_args()
    report = get_kpis if args.report == "kpis" else get_order_anomalies
    try:
        result = report(args.database, start_date=args.start, end_date=args.end)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
