"""Evaluate live EnterpriseIQ SQL answers against reference SQLite results."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from src.agents.workflow import EnterpriseAgent
from src.database.connection import get_connection
from src.llm.ollama import OllamaClient


@dataclass(frozen=True)
class SqlCase:
    key: str
    question: str
    reference_sql: str | None
    ordered: bool = False


SQL_CASES = (
    SqlCase("order-count", "How many orders are in the database?",
            "SELECT COUNT(*) FROM orders"),
    SqlCase("paid-count", "How many payments have status Paid?",
            "SELECT COUNT(*) FROM payments WHERE status='Paid'"),
    SqlCase("west-orders", "How many orders came from the West region?",
            "SELECT COUNT(*) FROM orders WHERE region='West'"),
    SqlCase("paid-paise", "What is the total cash collected in paise, counting only Paid payments?",
            "SELECT SUM(amount_paise) FROM payments WHERE status='Paid'"),
    SqlCase("inventory-low", "How many inventory records have quantity on hand at or below their reorder level?",
            "SELECT COUNT(*) FROM inventory WHERE quantity_on_hand <= reorder_level"),
    SqlCase("orders-by-region", "Show each region and its order count, sorted by region alphabetically.",
            "SELECT region, COUNT(*) FROM orders GROUP BY region ORDER BY region", True),
    SqlCase("refunds", "What is the total amount of completed refunds in paise?",
            "SELECT SUM(refund_amount_paise) FROM returns WHERE status='Refunded'"),
    SqlCase("nonexistent-payroll", "What was the total employee salary in November 2025?", None),
    SqlCase("nonexistent-coupons", "Which order used the coupon code HOLIDAY50?", None),
)

FOLLOWUP_CASES = (
    SqlCase("delivered", "How many shipments are marked Delivered?",
            "SELECT COUNT(*) FROM shipments WHERE status='Delivered'"),
    SqlCase("october-orders", "How many orders were placed in October 2025?",
            "SELECT COUNT(*) FROM orders WHERE order_date>='2025-10-01' AND order_date<'2025-11-01'"),
    SqlCase("electronics-products", "How many products are in the Electronics category?",
            "SELECT COUNT(*) FROM products p JOIN categories c USING(category_id) WHERE c.category_name='Electronics'"),
    SqlCase("unavailable-traffic", "How many unique visitors browsed the website in May 2024?", None),
    SqlCase("unavailable-stock-history", "What was the daily warehouse stock level for each date in July 2024?", None),
)

POLICY_CASES = (
    ("return-window", "What is the policy for returning merchandise and receipts?", "returns.md"),
    ("carrier", "What is the shipping policy for overdue in-transit shipments and carrier escalation?", "shipping.md"),
    ("replenishment", "What is the warehouse inventory policy for reorder level and replenishment?", "inventory.md"),
    ("out-of-domain", "What is the policy on galactic astronomy telescopes?", None),
)


def same_rows(actual, expected, *, ordered=False):
    received, reference = [tuple(row) for row in actual], [tuple(row) for row in expected]
    return received == reference if ordered else sorted(received, key=repr) == sorted(reference, key=repr)


def _summary(results):
    return {"passed": sum(r["passed"] for r in results), "cases": len(results),
            "median_seconds": round(median(r["seconds"] for r in results), 3) if results else None,
            "details": results}


def evaluate(agent, database_path=None, *, include_llm=False, sql_cases=SQL_CASES, policy_cases=POLICY_CASES):
    sql, reference = [], []
    if include_llm:
        # Compute ground truth directly from SQLite, not from model output or hardcoded totals.
        with get_connection(database_path) as db:
            for case in sql_cases:
                reference.append([tuple(r) for r in db.execute(case.reference_sql)]
                                 if case.reference_sql is not None else None)
        for case, expected in zip(sql_cases, reference, strict=True):
            start = perf_counter()
            result = agent.ask(case.question, "sql")
            seconds = round(perf_counter() - start, 3)
            status = result["status"]
            passed = (status == "abstained" if expected is None else
                      status == "ok" and not result.get("truncated")
                      and same_rows(result.get("rows", []), expected, ordered=case.ordered))
            sql.append({"id": case.key, "status": status, "passed": passed,
                        "seconds": seconds, "generated_sql": result.get("sql")})
    policy = []
    for key, question, source in policy_cases:
        start = perf_counter()
        result = agent.ask(question, "rag")
        seconds = round(perf_counter() - start, 3)
        status = result["status"]
        hits = result.get("evidence", [])
        found = hits[0]["source"] if hits else None
        passed = (status == "abstained" and not hits if source is None
                  else status == "ok" and found == source)
        policy.append({"id": key, "status": status, "passed": passed, "seconds": seconds,
                       "top_source": found})
    return {"text_to_sql": _summary(sql) if include_llm else None, "retrieval": _summary(policy)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--include-llm", action="store_true")
    parser.add_argument("--model", help="Override the configured local Ollama model")
    parser.add_argument("--suite", choices=("baseline", "followup"), default="baseline")
    parser.add_argument("--json-output", type=Path, help="Write to a new file (never overwrite)")
    args = parser.parse_args()
    agent = EnterpriseAgent(args.database, model=OllamaClient(model=args.model))
    cases = SQL_CASES if args.suite == "baseline" else FOLLOWUP_CASES
    result = evaluate(agent, args.database, include_llm=args.include_llm, sql_cases=cases)
    result["suite"] = args.suite
    if args.include_llm:
        result["model"] = agent.model.model
    serialized = json.dumps(result, indent=2, allow_nan=False)
    if args.json_output:
        with args.json_output.open("x", encoding="utf-8") as report:
            report.write(serialized + "\n")
    print(serialized)
    return int(any(section and section["passed"] != section["cases"]
                   for section in (result["text_to_sql"], result["retrieval"])))


if __name__ == "__main__":
    raise SystemExit(main())
