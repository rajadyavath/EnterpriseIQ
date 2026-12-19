"""Build a fresh synthetic snapshot and compare API values after restore/restart."""
import argparse
from contextlib import closing
import json
import sqlite3
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from src.analytics.business import get_kpis
from src.data_engineering.config import load_dataset_config
from src.data_engineering.exporter import export_dataset
from src.data_engineering.ingestion import ingest_snapshot
from src.data_engineering.transactions import TransactionGenerator

CHECK_APP = """
import json
from fastapi.testclient import TestClient
from src.api.app import app
with TestClient(app, base_url="http://localhost") as client:
    health = client.get('/api/health')
    assert health.status_code == 200
    kpis = client.get('/api/kpis')
    assert kpis.status_code == 200, kpis.text
    print(json.dumps(kpis.json(), sort_keys=True))
"""


def api_snapshot(db: Path) -> dict:
    env = {**os.environ, "DATABASE_PATH": str(db)}
    output = subprocess.check_output([sys.executable, "-c", CHECK_APP], env=env, text=True)
    return json.loads(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", action="store_true", help="Additionally verify fresh application processes")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="enterpriseiq-recovery-drill-") as temp:
        root = Path(temp)
        source = root / "source.db"
        backup = root / "backup.db"
        restore = root / "restored.db"
        config = load_dataset_config()
        export_dataset(TransactionGenerator(config).generate_full_dataset(), config, root / "raw")
        loaded = ingest_snapshot(root / "raw", source)
        snapshot = api_snapshot if args.api else get_kpis
        before = snapshot(source)
        for operation in (("backup", source, backup), ("restore", backup, restore)):
            subprocess.run([sys.executable, "-m", "src.database.recovery", *map(str, operation)], check=True)
        after = snapshot(restore)
        with closing(sqlite3.connect(restore)) as connection:
            for table, count in loaded['table_counts'].items():
                if connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] != count:
                    raise RuntimeError(f'Restored count mismatch for {table}')
        if before != after:
            raise RuntimeError("KPI mismatch after restore")
        print(f"Verified {loaded['total_records']:,} records across {len(loaded['table_counts'])} tables.")
        print("All table counts and KPI fields matched.")
        if args.api:
            print("Fresh FastAPI processes: /api/health and /api/kpis both returned 200.")


if __name__ == "__main__":
    main()
