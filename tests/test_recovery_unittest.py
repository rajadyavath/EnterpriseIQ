from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.directory = Path(t.name)
        self.original = self.directory / "original.db"
        self.backup = self.directory / "backup.db"
        self.restored = self.directory / "restored.db"

    def run_cli(self, op, src, dst):
        return subprocess.run([sys.executable, "-m", "src.database.recovery",
                               op, str(src), str(dst)], capture_output=True, text=True)

    def test_backup_restore_committed_wal_and_restart(self):
        with closing(sqlite3.connect(self.original)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("CREATE TABLE orders(id INTEGER PRIMARY KEY, cents INTEGER)")
            writer.execute("INSERT INTO orders VALUES(1, 725)")
            writer.commit()
            writer.execute("INSERT INTO orders VALUES(2, 900)")
            self.assertTrue(Path(str(self.original) + "-wal").exists())
            r = self.run_cli("backup", self.original, self.backup)
            self.assertEqual(r.returncode, 0, r.stderr)
            writer.rollback()
        self.assertEqual(self.run_cli("restore", self.backup, self.restored).returncode, 0)
        if os.name == "posix":
            self.assertEqual(self.restored.stat().st_mode & 0o777, 0o600)
        r = subprocess.run([sys.executable, "-c",
                            "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('select count(*),sum(cents) from orders').fetchone())",
                            str(self.restored)], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "(1, 725)"))

    def test_missing_and_malformed_source(self):
        r = self.run_cli("backup", self.original, self.backup)
        self.assertNotEqual(r.returncode, 0)
        self.original.write_text("not a database")
        self.assertNotEqual(self.run_cli("restore", self.original, self.restored).returncode, 0)
        self.assertFalse(self.backup.exists())
        self.assertFalse(self.restored.exists())
        self.assertEqual(list(self.directory.glob(".recovery-*")), [])

    def test_existing_destination_is_unchanged(self):
        with closing(sqlite3.connect(self.original)) as db:
            db.execute("CREATE TABLE orders(id INTEGER PRIMARY KEY)")
        self.backup.write_bytes(b"do not overwrite")
        self.assertNotEqual(self.run_cli("backup", self.original, self.backup).returncode, 0)
        self.assertEqual(self.backup.read_bytes(), b"do not overwrite")

    def test_foreign_key_failure(self):
        with closing(sqlite3.connect(self.original)) as db:
            db.executescript("CREATE TABLE stores(id INTEGER PRIMARY KEY); CREATE TABLE orders(store_id REFERENCES stores(id)); INSERT INTO orders VALUES(7);")
        self.assertNotEqual(self.run_cli("restore", self.original, self.restored).returncode, 0)
        self.assertFalse(self.restored.exists())


if __name__ == "__main__":
    unittest.main()
