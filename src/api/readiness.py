"""Bounded, read-only dataset readiness probe. Never calls the model."""
import sqlite3
from contextlib import closing
from pathlib import Path
from time import monotonic

from src.data_engineering.exporter import TABLE_ORDER


def database_readiness(path: Path) -> str:
    """Return a bounded status code; never include paths or SQLite error text."""
    try:
        endpoint = path.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(endpoint, uri=True, timeout=0.25)) as conn:
            deadline = monotonic() + 0.25
            conn.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
            conn.execute("PRAGMA query_only=ON")
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_schema WHERE type='table'"
            )}
            if not set(TABLE_ORDER).issubset(tables):
                return "schema_missing"
            # A bounded lookup per required table catches unreadable table pages.
            # Only orders must be nonempty: some valid cohorts can have no returns.
            for name in TABLE_ORDER:
                row = conn.execute(f'SELECT 1 FROM "{name}" LIMIT 1').fetchone()
                if name == "orders" and row is None:
                    return "dataset_empty"
    except (OSError, sqlite3.Error):
        return "database_unavailable"
    return "ready"
