"""Audit synthetic order, payment and refund amounts without modifying SQLite."""
import argparse
import json
from pathlib import Path

from src.database.connection import get_connection


ORDER_TOTALS = """
WITH lines AS (
    SELECT order_id, SUM(quantity * unit_price_paise - discount_paise) AS expected
    FROM order_items GROUP BY order_id
), refunds AS (
    SELECT i.order_id, SUM(r.refund_amount_paise) AS amount
    FROM returns r JOIN order_items i USING (order_item_id)
    WHERE r.status = 'Refunded' GROUP BY i.order_id
)
SELECT o.order_id, o.status, l.expected, p.status AS payment_status,
       p.amount_paise AS payment_amount, COALESCE(r.amount, 0) AS refunded
FROM orders o LEFT JOIN lines l USING (order_id)
LEFT JOIN payments p USING (order_id) LEFT JOIN refunds r USING (order_id)
ORDER BY o.order_id
"""

RETURN_CHECK = """
SELECT r.return_id, i.order_id, r.status, r.quantity AS returned,
       i.quantity, r.refund_amount_paise AS actual,
       ((i.quantity*i.unit_price_paise-i.discount_paise)*r.quantity)/i.quantity
            AS prorated, o.status AS order_status, p.status AS payment_status
FROM returns r JOIN order_items i USING (order_item_id)
JOIN orders o USING (order_id) LEFT JOIN payments p USING (order_id)
ORDER BY r.return_id
"""


def reconcile(database_path: Path | None = None, *, issue_limit: int = 20) -> dict:
    """Return a snapshot audit. Monetary values are integer paise, not revenue."""
    if not 0 <= issue_limit <= 1000:
        raise ValueError("issue_limit must be between 0 and 1000")
    totals = dict.fromkeys(("orders", "expected_non_cancelled_paise",
                            "cancelled_order_value_paise", "paid_paise",
                            "pending_payment_paise", "failed_payment_paise",
                            "unclassified_payment_paise", "refunded_paise", "net_cash_paise"), 0)
    issue_counts = {}
    issues = []

    def flag(code, order_id=None, return_id=None):
        issue_counts[code] = issue_counts.get(code, 0) + 1
        if len(issues) < issue_limit:
            issues.append({"code": code, "order_id": order_id, "return_id": return_id})

    with get_connection(database_path) as connection:
        # Both reports read the same snapshot even if a writer commits mid-audit.
        connection.execute("BEGIN")
        for relation in connection.execute("PRAGMA foreign_key_check"):
            flag("foreign_key_violation")
        for row in connection.execute(ORDER_TOTALS):
            totals["orders"] += 1
            oid, status, expected, payment_status, amount, refunded = tuple(row)
            if expected is None:
                flag("missing_order_items", oid)
            else:
                bucket = "cancelled_order_value_paise" if status == "Cancelled" else "expected_non_cancelled_paise"
                totals[bucket] += expected
            if payment_status is None:
                flag("missing_payment", oid)
            else:
                bucket = {"Paid": "paid_paise", "Pending": "pending_payment_paise",
                          "Failed": "failed_payment_paise"}.get(payment_status, "unclassified_payment_paise")
                totals[bucket] += amount
                if bucket == "unclassified_payment_paise":
                    flag("unsupported_payment_status", oid)
                if expected is not None and expected != amount:
                    flag("payment_amount_mismatch", oid)
                allowed = {"Completed": {"Paid"}, "Shipped": {"Paid"},
                           "Pending": {"Pending", "Paid"}, "Cancelled": {"Failed"}}
                if payment_status not in allowed.get(status, set()):
                    flag("payment_lifecycle_mismatch", oid)
            if refunded > (amount if payment_status == "Paid" else 0):
                flag("refund_exceeds_collection", oid)
            totals["refunded_paise"] += refunded
        for row in connection.execute(RETURN_CHECK):
            rid, oid, status, returned, quantity, actual, prorated, order_status, payment_status = tuple(row)
            if returned > quantity:
                flag("return_quantity_exceeds_purchase", oid, rid)
            if actual != (prorated if status == "Refunded" else 0):
                flag("refund_amount_mismatch", oid, rid)
            if status == "Refunded" and (order_status != "Completed" or payment_status != "Paid"):
                flag("refund_without_completed_payment", oid, rid)

    totals["net_cash_paise"] = totals["paid_paise"] - totals["refunded_paise"]
    return {"currency": "INR", "monetary_unit": "paise", "status":
            "FAIL" if issue_counts else "PASS" if totals["orders"] else "EMPTY",
            "totals": totals, "issue_count": sum(issue_counts.values()),
            "issue_counts": issue_counts, "issues": issues}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--issue-limit", type=int, choices=range(0, 1001), metavar="0-1000", default=20)
    args = parser.parse_args()
    report = reconcile(args.database, issue_limit=args.issue_limit)
    print(json.dumps(report, indent=2))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
