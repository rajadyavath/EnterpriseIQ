"""Initialize a disposable synthetic single-company state directory."""
import argparse
from pathlib import Path

from src.config import PROJECT_ROOT
from src.data_engineering.config import load_dataset_config
from src.data_engineering.exporter import export_dataset
from src.data_engineering.ingestion import ingest_snapshot
from src.data_engineering.transactions import TransactionGenerator


def initialize_state(target: Path) -> dict:
    target = target.resolve()
    if target.is_relative_to(PROJECT_ROOT.resolve()):
        raise ValueError("Choose a fresh state directory outside the source checkout")
    # Do not overwrite or reuse any existing directory (even if empty).
    target.mkdir(mode=0o700, exist_ok=False)
    config = load_dataset_config()
    export_dataset(TransactionGenerator(config).generate_full_dataset(), config, target / "raw")
    return ingest_snapshot(target / "raw", target / "enterprise.db")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state_dir", type=Path, help="New directory below an existing private parent")
    args = parser.parse_args()
    try:
        result = initialize_state(args.state_dir)
    except (ValueError, OSError) as e:
        parser.exit(1, f"Initialization failed: {e}\n")
    print(f"Verified synthetic initialization: {result['total_records']:,} records, {len(result['table_counts'])} tables.")
    print(f"Database: {result['database_path']}")


if __name__ == "__main__":
    main()
