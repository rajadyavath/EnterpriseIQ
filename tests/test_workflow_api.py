from fastapi.testclient import TestClient
import pytest

from src.agents.workflow import EnterpriseAgent
from src.api.app import create_app
from src.database.connection import initialize_database, get_connection
from src.llm.ollama import LocalModelError


class Model:
    def __init__(self, reply):
        self.reply = reply

    def generate(self, prompt, *, system, max_tokens):
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def local_db(tmp_path):
    path = initialize_database(tmp_path / "demo.db")
    with get_connection(path, read_only=False) as db:
        db.execute("INSERT INTO categories VALUES (1, 'Test')")
    return path


def test_real_langgraph_routes_and_combines(local_db):
    model = Model("SELECT COUNT(*) AS category_count FROM categories")
    workflow = EnterpriseAgent(local_db, model=model)
    sql = workflow.ask("How many categories?")
    assert sql["route"] == "sql" and sql["rows"] == [[1]]
    rag = workflow.ask("What is the return window policy?")
    assert rag["route"] == "rag" and rag["evidence"][0]["source"] == "returns.md"
    both = workflow.ask("Count categories; What is the return policy?", "hybrid")
    assert both["status"] == "ok" and both["evidence"] and both["rows"] == [[1]]


def test_workflow_abstains_blocks_and_reports_unavailable(local_db):
    workflow = EnterpriseAgent(local_db, model=Model("UNANSWERABLE"))
    assert workflow.ask("unknown", "sql")["status"] == "abstained"
    assert workflow.ask("galactic astronomy telescopes", "rag")["status"] == "abstained"
    blocked = EnterpriseAgent(local_db, model=Model("UPDATE categories SET category_name='x'"))
    assert blocked.ask("test", "sql")["status"] == "blocked"
    unavailable = EnterpriseAgent(local_db, model=Model(LocalModelError("hidden detail")))
    result = unavailable.ask("Count categories; Explain the return policy", "hybrid")
    assert result["status"] == "partial"
    assert "hidden detail" not in result["answer"]
    with pytest.raises(ValueError):
        workflow.ask("   ")


def test_api_and_dashboard_on_same_origin(local_db):
    app = create_app(local_db, engine=EnterpriseAgent(local_db, model=Model("SELECT COUNT(*) AS n FROM categories")))
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/api/health").json()["model_checked"] is False
        assert client.get("/api/kpis").json()["total_orders"] == 0
        assert client.get("/api/anomalies").json()["series"] == []
        assert client.get("/api/kpis?start_date=2025-02-31").status_code == 422
        assert client.post("/api/ask", data={"question": "hi"}).status_code == 415
        assert client.post("/api/ask", json={"question": " "}).status_code == 422
        assert client.post("/api/ask", json={"question": "hi", "route": "unknown"}).status_code == 422
        answer = client.post("/api/ask", json={"question": "Count categories", "route": "sql"})
        assert answer.json()["rows"] == [[1]]
        assert answer.headers["cache-control"] == "no-store"
        dashboard = client.get("/dashboard/")
        assert dashboard.status_code == 200 and "EnterpriseIQ" in dashboard.text
        assert "frame-ancestors 'none'" in dashboard.headers["content-security-policy"]
        assert client.get("/dashboard/dashboard.js").status_code == 200
        assert client.get("/api/health", headers={"host": "untrusted.example"}).status_code == 400


def test_missing_database_is_not_healthy_data_response(tmp_path):
    with TestClient(create_app(tmp_path / "missing.db"), base_url="http://localhost") as c:
        assert c.get("/api/kpis").status_code == 503
