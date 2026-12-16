from evaluation.run import evaluate, same_rows, SqlCase
from src.database.connection import initialize_database, get_connection


class Stub:
    def __init__(self, result):
        self.result = result

    def ask(self, question, route):
        return self.result


def test_match_respects_duplicate_counts_and_requested_order():
    assert same_rows([[2], [1]], [[1], [2]])
    assert not same_rows([[2], [1]], [[1], [2]], ordered=True)
    assert not same_rows([[1], [1]], [[1]])


def test_eval_uses_actual_reference_not_a_fixed_answer(tmp_path):
    path = initialize_database(tmp_path / "eval.db")
    with get_connection(path, read_only=False) as conn:
        conn.executemany("INSERT INTO categories VALUES (?,?)", [(1, "x"), (2, "y")])
    cases = [SqlCase("count", "How many categories?", "SELECT COUNT(*) FROM categories")]
    one = evaluate(Stub({"status": "ok", "rows": [[1]]}), path,
                   include_llm=True, sql_cases=cases, policy_cases=[])
    two = evaluate(Stub({"status": "ok", "rows": [[2]]}), path,
                   include_llm=True, sql_cases=cases, policy_cases=[])
    assert one["text_to_sql"]["passed"] == 0
    assert two["text_to_sql"]["passed"] == 1


def test_unavailable_is_not_a_successful_abstention(tmp_path):
    path = initialize_database(tmp_path / "eval.db")
    report = evaluate(Stub({"status": "unavailable"}), path, include_llm=True,
                      sql_cases=[SqlCase("unsupported", "Pay?", None)], policy_cases=[])
    assert report["text_to_sql"]["passed"] == 0
