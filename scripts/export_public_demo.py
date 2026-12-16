"""Build a static demo from the committed synthetic generator and policies."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from src.analytics.business import get_kpis, get_order_anomalies
from src.config import PROJECT_ROOT
from src.data_engineering.config import load_dataset_config
from src.data_engineering.exporter import export_dataset
from src.data_engineering.ingestion import ingest_snapshot
from src.data_engineering.transactions import TransactionGenerator
from src.rag.hybrid import HybridIndex
from src.security.sql import execute_safe_query

# The public build never reads the checkout's existing database or raw files.
EXAMPLES = {
    "returns": "What is the return window for eligible retail orders?",
    "finance": "How are completed refunds recognized in financial reconciliation?",
    "shipping": "What is the shipping escalation procedure for an overdue order?",
    "inventory": "When should inventory be replenished at the reorder level?",
}
OVERVIEW_FIELDS = {
    "total_orders", "completed_orders", "booked_order_paise", "collected_paise",
    "refunded_paise", "net_collected_paise", "on_time_delivery_rate", "low_stock_positions",
}
SAMPLE_SQL = "SELECT status, COUNT(order_id) AS orders FROM orders GROUP BY status ORDER BY status"


def make_payload(database: Path) -> dict:
    reports = {}
    for key in ("all", "2024", "2025"):
        period = {} if key == "all" else {"start_date": f"{key}-01-01", "end_date": f"{key}-12-31"}
        kpis = get_kpis(database, **period)
        reports[key] = {
            "kpis": {name: kpis[name] for name in sorted(OVERVIEW_FIELDS)},
            "anomalies": get_order_anomalies(database, **period),
        }
    index = HybridIndex.from_directory(PROJECT_ROOT / "docs" / "policies")
    questions = {}
    for key, question in EXAMPLES.items():
        hits = index.search(question, top_k=3)
        questions[key] = {
            "route": "policy example", "status": "ok" if hits else "abstained",
            "answer": (f"{hits[0].source}, lines {hits[0].start_line}–{hits[0].end_line}:\n{hits[0].text}"
                       if hits else "No relevant policy evidence was found."),
            "evidence": [asdict(hit) for hit in hits],
        }
    result = execute_safe_query(SAMPLE_SQL, database)
    questions["sql"] = {
        "route": "SQL example", "status": "ok",
        "answer": "This fixed query was validated and executed against the synthetic snapshot. No model was used.",
        "sql": SAMPLE_SQL, "columns": result.columns, "rows": result.rows,
    }
    return {"reports": reports, "questions": questions}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New, non-existing build directory")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=output.parent) as staging:
        root = Path(staging)
        config = load_dataset_config(PROJECT_ROOT / "configs" / "dataset.json")
        raw = root / "raw"
        database = root / "synthetic.db"
        export_dataset(TransactionGenerator(config).generate_full_dataset(), config, raw)
        ingest_snapshot(raw, database)
        payload = make_payload(database)

    (output / "demo-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True),
        encoding="utf-8",
    )
    for name in ("demo.js", "styles.css", "dashboard.js"):
        shutil.copyfile(PROJECT_ROOT / "frontend" / name, output / name)
    shutil.copyfile(PROJECT_ROOT / "frontend" / "demo.html", output / "index.html")
    (output / ".nojekyll").touch()


if __name__ == "__main__":
    main()
