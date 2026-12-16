"""Replay historical synthetic orders into a separate SQLite event journal."""

import argparse
import hashlib
import json
import math
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from src.config import settings
from src.database.connection import get_connection


APP_ID = 0x45495153  # EIQS
SCHEMA_VERSION = 1
MAX_SOURCE_ORDERS = 100_000
MAX_EVENTS_PER_RUN = 1_000
EVENT_QUERY = """
SELECT o.order_date, o.order_id, o.region, o.sales_channel, o.status,
       COUNT(i.order_item_id) AS line_count,
       COALESCE(SUM(i.quantity * i.unit_price_paise - i.discount_paise), 0)
FROM orders o LEFT JOIN order_items i USING (order_id)
GROUP BY o.order_id
ORDER BY o.order_date, o.order_id
LIMIT ?
"""


class ReplayError(ValueError):
    """A replay safety or snapshot invariant failed."""


@dataclass(frozen=True)
class OrderEvent:
    sequence: int
    order_date: str
    order_id: int
    region: str
    sales_channel: str
    snapshot_status: str
    line_count: int
    order_value_paise: int

    def payload(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"), sort_keys=True)


@dataclass(frozen=True)
class ReplayResult:
    processed: int
    checkpoint: int
    source_orders: int
    remaining: int


def _read_events(source: Path) -> tuple[list[OrderEvent], str]:
    events = []
    digest = hashlib.sha256()
    with get_connection(source) as conn:
        for seq, row in enumerate(conn.execute(EVENT_QUERY, (MAX_SOURCE_ORDERS + 1,)), 1):
            if seq > MAX_SOURCE_ORDERS:
                raise ReplayError(f"Source exceeds {MAX_SOURCE_ORDERS:,} orders")
            event = OrderEvent(seq, *row)
            try:
                canonical_date = date.fromisoformat(event.order_date).isoformat()
            except (TypeError, ValueError) as exc:
                raise ReplayError(f"Invalid source date for order {event.order_id}") from exc
            if canonical_date != event.order_date or event.line_count < 1:
                raise ReplayError(f"Invalid source order {event.order_id}: date or line items")
            digest.update(event.payload().encode("utf-8") + b"\n")
            events.append(event)

    return events, digest.hexdigest()


def _open_checkpoint(conn: sqlite3.Connection, digest: str, order_count: int) -> int:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        app_id = conn.execute("PRAGMA application_id").fetchone()[0]
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if app_id == version == 0:
            existing = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 1"
            ).fetchone()
            if existing is not None:
                raise ReplayError("Journal is an existing non-replay database")
            conn.execute(f"PRAGMA application_id = {APP_ID}")
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("""
                CREATE TABLE replay_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    source_digest TEXT NOT NULL,
                    source_orders INTEGER NOT NULL CHECK (source_orders >= 0),
                    last_sequence INTEGER NOT NULL CHECK (
                        last_sequence >= 0 AND last_sequence <= source_orders
                    )
                )
            """)
            conn.execute("""
                CREATE TABLE order_events (
                    sequence INTEGER PRIMARY KEY CHECK (sequence > 0),
                    order_id INTEGER NOT NULL UNIQUE,
                    order_date TEXT NOT NULL,
                    order_value_paise INTEGER NOT NULL,
                    payload_json TEXT NOT NULL
                )
            """)
            conn.execute("INSERT INTO replay_state VALUES (1, ?, ?, 0)", (digest, order_count))
        elif app_id != APP_ID or version != SCHEMA_VERSION:
            raise ReplayError("Journal is not a supported EnterpriseIQ replay database")

        row = conn.execute(
            "SELECT source_digest, source_orders, last_sequence FROM replay_state WHERE id = 1"
        ).fetchone()
        if row is None or row[:2] != (digest, order_count):
            raise ReplayError("Source snapshot differs; choose a new journal")
        checkpoint = row[2]
        count, latest = conn.execute(
            "SELECT COUNT(*), COALESCE(MAX(sequence), 0) FROM order_events"
        ).fetchone()
        if count != checkpoint or latest != checkpoint:
            raise ReplayError("Journal and checkpoint disagree")

    return checkpoint


def _commit_event(conn: sqlite3.Connection, event: OrderEvent) -> None:
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        changed = conn.execute(
            "UPDATE replay_state SET last_sequence = ? WHERE id = 1 AND last_sequence = ?",
            (event.sequence, event.sequence - 1),
        ).rowcount
        if changed != 1:
            raise ReplayError("Another replay advanced this journal; rerun to resume")
        conn.execute(
            "INSERT INTO order_events VALUES (?, ?, ?, ?, ?)",
            (event.sequence, event.order_id, event.order_date,
             event.order_value_paise, event.payload()),
        )


def replay_orders(
    journal: Path,
    *,
    source: Path | None = None,
    limit: int = 25,
    interval_seconds: float = 0,
    on_event: Callable[[OrderEvent], None] | None = None,
) -> ReplayResult:
    """Commit ordered observations in bounded, resumable runs."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_EVENTS_PER_RUN:
        raise ReplayError(f"limit must be an integer from 1 to {MAX_EVENTS_PER_RUN}")
    if not math.isfinite(interval_seconds) or not 0 <= interval_seconds <= 5:
        raise ReplayError("interval_seconds must be finite and between 0 and 5")
    src = Path(source or settings.resolved_database_path).resolve(strict=True)
    target = Path(journal).resolve()
    if target.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
        raise ReplayError("Use a .db, .sqlite, or .sqlite3 journal filename")
    canonical = settings.resolved_database_path.resolve()
    for protected in (src, canonical):
        if target == protected or (target.exists() and protected.exists() and target.samefile(protected)):
            raise ReplayError("The replay journal must not be the source or configured enterprise database")
    events, digest = _read_events(src)
    if not events:
        raise ReplayError("No orders to replay; ingest the synthetic snapshot first")
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target, timeout=5)) as conn:
        checkpoint = _open_checkpoint(conn, digest, len(events))
        batch = events[checkpoint : checkpoint + limit]
        for index, event in enumerate(batch):
            if index and interval_seconds:
                time.sleep(interval_seconds)
            _commit_event(conn, event)
            if on_event is not None:
                on_event(event)

    latest = checkpoint + len(batch)
    return ReplayResult(len(batch), latest, len(events), len(events) - latest)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Default: the configured database")
    parser.add_argument("--journal", type=Path, required=True, help="Separate replay database")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--interval-seconds", type=float, default=0)
    parser.add_argument("--emit-events", action="store_true", help="Print each committed event as JSON")
    args = parser.parse_args()
    try:
        result = replay_orders(
            args.journal, source=args.source, limit=args.limit,
            interval_seconds=args.interval_seconds,
            on_event=(lambda event: print(event.payload(), flush=True)) if args.emit_events else None,
        )
    except (OSError, sqlite3.Error, ReplayError) as exc:
        parser.exit(1, f"Replay failed: {exc}\n")
    print(json.dumps({"summary": asdict(result)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
