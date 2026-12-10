import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from src.config import settings


SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def initialize_database(
    database_path: Path | None = None,
) -> Path:
    """Create the enterprise database and its schema."""

    path = Path(
        database_path or settings.resolved_database_path
    ).resolve()

    path.parent.mkdir(parents=True, exist_ok=True)

    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    connection = sqlite3.connect(path)

    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema)
        connection.commit()
    finally:
        connection.close()

    return path


@contextmanager
def get_connection(
    database_path: Path | None = None,
    *,
    read_only: bool = True,
) -> Iterator[sqlite3.Connection]:
    """Open a managed database connection."""

    path = Path(
        database_path or settings.resolved_database_path
    ).resolve()

    if read_only:
        uri = f"{path.as_uri()}?mode=ro"
        connection = sqlite3.connect(
            uri, uri=True, timeout=10
        )
    else:
        connection = sqlite3.connect(
            path, timeout=10
        )

    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        if read_only:
            connection.execute("PRAGMA query_only = ON")

        yield connection

        if not read_only:
            connection.commit()

    except Exception:
        if not read_only:
            connection.rollback()
        raise

    finally:
        connection.close()


def list_tables(
    database_path: Path | None = None,
) -> list[str]:
    """Return the names of application database tables."""

    with get_connection(database_path) as connection:
        rows = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()

    return [row["name"] for row in rows]


if __name__ == "__main__":
    path = initialize_database()

    print(f"Database created: {path}")

    tables = list_tables(path)

    print(f"Total tables: {len(tables)}")

    for table in tables:
        print(f"  - {table}")
