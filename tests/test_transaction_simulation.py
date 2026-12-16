import json
import sqlite3

import pytest

from src.data_engineering.simulation import ReplayError, main, replay_orders
from src.database.connection import get_connection, initialize_database


@pytest.fixture
def source(tmp_path):
    target = initialize_database(tmp_path / "source.db")
    with get_connection(target, read_only=False) as conn:
        conn.executescript("""
            INSERT INTO customers VALUES (1,'Demo','Pune','West','Consumer','2025-01-01');
            INSERT INTO categories VALUES (1,'Supplies');
            INSERT INTO suppliers VALUES (1,'Demo Supplier','Pune',2,95);
            INSERT INTO products VALUES (1,'S1','Demo SKU',1,1,100,200,1);
            INSERT INTO orders VALUES (1,1,'2025-01-03','West','Online','Pending');
            INSERT INTO orders VALUES (2,1,'2025-01-02','West','Retail','Completed');
            INSERT INTO orders VALUES (3,1,'2025-01-02','West','Online','Cancelled');
            INSERT INTO order_items VALUES (1,1,1,2,200,100,5);
            INSERT INTO order_items VALUES (2,2,1,3,200,100,0);
            INSERT INTO order_items VALUES (3,3,1,1,200,100,10);
        """)
    return target


def test_replay_is_ordered_resumable_and_keeps_source_immutable(source, tmp_path):
    log = tmp_path / "journal.db"
    before = source.read_bytes()
    seen = []
    first = replay_orders(log, source=source, limit=2, on_event=seen.append)
    resumed = replay_orders(log, source=source, limit=2, on_event=seen.append)
    exhausted = replay_orders(log, source=source, on_event=seen.append)
    assert [event.order_id for event in seen] == [2, 3, 1]
    assert [event.order_value_paise for event in seen] == [600, 190, 395]
    assert (first.processed, first.checkpoint, first.remaining) == (2, 2, 1)
    assert (resumed.processed, resumed.checkpoint, resumed.remaining) == (1, 3, 0)
    assert exhausted.processed == 0
    assert source.read_bytes() == before
    with get_connection(log) as conn:
        assert conn.execute("SELECT COUNT(*) FROM order_events").fetchone()[0] == 3


def test_failed_insert_does_not_advance_checkpoint(source, tmp_path):
    log = tmp_path / "journal.db"
    replay_orders(log, source=source, limit=1)
    with get_connection(log, read_only=False) as conn:
        conn.execute("""
            CREATE TRIGGER reject_second BEFORE INSERT ON order_events
            WHEN NEW.sequence = 2 BEGIN SELECT RAISE(ABORT, 'test failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="test failure"):
        replay_orders(log, source=source)
    with get_connection(log, read_only=False) as conn:
        assert conn.execute("SELECT last_sequence FROM replay_state").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM order_events").fetchone()[0] == 1
        conn.execute("DROP TRIGGER reject_second")
    assert replay_orders(log, source=source).processed == 2


def test_callback_failure_leaves_committed_event_resumable(source, tmp_path):
    log = tmp_path / "journal.db"

    def interrupt_after_commit(event):
        raise RuntimeError("test interruption")

    with pytest.raises(RuntimeError, match="test interruption"):
        replay_orders(log, source=source, on_event=interrupt_after_commit)
    seen = []
    assert replay_orders(log, source=source, on_event=seen.append).processed == 2
    assert [event.sequence for event in seen] == [2, 3]


def test_refuses_source_or_unrelated_database(source, tmp_path):
    unrelated = initialize_database(tmp_path / "unrelated.db")
    original = unrelated.read_bytes()
    with pytest.raises(ReplayError, match="must not be"):
        replay_orders(source, source=source)
    with pytest.raises(ReplayError, match="non-replay"):
        replay_orders(unrelated, source=source)
    assert unrelated.read_bytes() == original


def test_refuses_changed_snapshot(source, tmp_path):
    log = tmp_path / "journal.db"
    replay_orders(log, source=source, limit=1)
    with get_connection(source, read_only=False) as conn:
        conn.execute("UPDATE orders SET status = 'Shipped' WHERE order_id = 1")
    with pytest.raises(ReplayError, match="snapshot differs"):
        replay_orders(log, source=source)


@pytest.mark.parametrize("arguments", [
    {"limit": 0}, {"limit": 1001}, {"limit": True},
    {"interval_seconds": -1}, {"interval_seconds": float("nan")}, {"interval_seconds": 6},
])
def test_invalid_bounds_leave_no_journal(source, tmp_path, arguments):
    log = tmp_path / "journal.db"
    with pytest.raises(ReplayError):
        replay_orders(log, source=source, **arguments)
    assert not log.exists()


def test_empty_snapshot_leaves_no_journal(tmp_path):
    empty = initialize_database(tmp_path / "empty.db")
    log = tmp_path / "journal.db"
    with pytest.raises(ReplayError, match="No orders"):
        replay_orders(log, source=empty)
    assert not log.exists()


def test_cli_emits_committed_events_and_summary(source, tmp_path, monkeypatch, capsys):
    log = tmp_path / "journal.db"
    monkeypatch.setattr("sys.argv", [
        "simulation", "--source", str(source), "--journal", str(log),
        "--limit", "1", "--emit-events",
    ])
    assert main() == 0
    event, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert event["order_id"] == 2
    assert summary["summary"] == {"processed": 1, "checkpoint": 1, "source_orders": 3, "remaining": 2}
