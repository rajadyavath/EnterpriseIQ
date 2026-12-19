"""Explicit-path SQLite backup and restore drill for private EnterpriseIQ instances."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile


def recover_copy(source: Path, destination: Path) -> None:
    source = source.resolve(strict=True)
    destination = destination.absolute()
    if not source.is_file():
        raise ValueError("Source must be a database file")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Destination already exists; refusing to overwrite")
    if not destination.parent.is_dir():
        raise ValueError("Create a private destination directory first")
    # The staging file is created with restricted permissions on POSIX.
    fd, scratch = tempfile.mkstemp(prefix=".recovery-", dir=destination.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(scratch)) as candidate:
                # SQLite's API includes committed WAL frames, unlike copying the main file alone.
                original.backup(candidate)
                if candidate.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Database integrity check failed")
                if candidate.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Foreign key check failed")
                if not candidate.execute("SELECT 1 FROM sqlite_schema WHERE name = 'orders' AND type = 'table'").fetchone():
                    raise ValueError("Expected EnterpriseIQ orders table missing")
        with open(scratch, "rb") as verified:
            os.fsync(verified.fileno())
        # On a local filesystem supporting hard links, publish atomically without clobbering
        # a destination that appeared after the initial existence check.
        os.link(scratch, destination)
    finally:
        Path(scratch).unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["backup", "restore"])
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        recover_copy(args.source, args.destination)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"{args.operation} failed: {exc}\n")
    print(f"{args.operation} verified: {args.destination}")


if __name__ == "__main__":
    main()
