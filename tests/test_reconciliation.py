import pytest

from src.data_engineering.config import load_dataset_config
from src.data_engineering.reconciliation import reconcile
from src.data_engineering.transactions import TransactionGenerator
from src.data_engineering.validator import insert_records
from src.database.connection import get_connection, initialize_database


@pytest.fixture
def ledger(tmp_path):
    path = initialize_database(tmp_path / "ledger.db")
    cfg = load_dataset_config().model_copy(update={"order_count": 210})
    data = TransactionGenerator(cfg).generate_full_dataset()
    with get_connection(path, read_only=False) as db:
        insert_records(db, data)
    return path, data


def test_reconciles_cash_without_join_fanout(ledger):
    path, data = ledger
    report = reconcile(path)
    paid = sum(p["amount_paise"] for p in data["payments"] if p["status"] == "Paid")
    refunded = sum(r["refund_amount_paise"] for r in data["returns"] if r["status"] == "Refunded")
    cancelled = {o["order_id"] for o in data["orders"] if o["status"] == "Cancelled"}
    expected = sum(i["quantity"] * i["unit_price_paise"] - i["discount_paise"]
                   for i in data["order_items"] if i["order_id"] not in cancelled)
    assert paid > 0 and refunded > 0
    assert report["status"] == "PASS"
    assert report["issue_count"] == 0
    assert report["totals"]["paid_paise"] == paid
    assert report["totals"]["refunded_paise"] == refunded
    assert report["totals"]["net_cash_paise"] == paid - refunded
    assert report["totals"]["expected_non_cancelled_paise"] == expected


def test_detects_mismatch_and_missing_payment_even_when_samples_capped(ledger):
    path, _ = ledger
    with get_connection(path, read_only=False) as db:
        db.execute("UPDATE payments SET amount_paise = amount_paise + 1 WHERE order_id = 1")
        db.execute("DELETE FROM payments WHERE order_id = 2")
    report = reconcile(path, issue_limit=0)
    assert report["status"] == "FAIL"
    assert report["issue_counts"]["payment_amount_mismatch"] == 1
    assert report["issue_counts"]["missing_payment"] == 1
    assert not report["issues"]


def test_detects_bad_refund_and_non_paid_lifecycle(ledger):
    path, _ = ledger
    with get_connection(path, read_only=False) as db:
        rid, oid = db.execute(
            "SELECT return_id, order_id FROM returns JOIN order_items USING(order_item_id) "
            "WHERE returns.status = 'Refunded' LIMIT 1"
        ).fetchone()
        db.execute("UPDATE returns SET refund_amount_paise = refund_amount_paise + 1 WHERE return_id = ?", (rid,))
        db.execute("UPDATE payments SET status = 'Pending' WHERE order_id = ?", (oid,))
    report = reconcile(path)
    assert report["issue_counts"]["refund_amount_mismatch"] == 1
    assert report["issue_counts"]["refund_without_completed_payment"] >= 1
    assert report["issue_counts"]["refund_exceeds_collection"] == 1
    assert {issue["order_id"] for issue in report["issues"]} == {oid}


def test_empty_database_reported_separately(tmp_path):
    path = initialize_database(tmp_path / "empty.db")
    assert reconcile(path)["status"] == "EMPTY"
    with pytest.raises(ValueError, match="issue_limit"):
        reconcile(path, issue_limit=-1)
