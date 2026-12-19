import logging
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.database.connection import initialize_database


def test_liveness_stays_up_when_data_is_absent(tmp_path, caplog):
    db = tmp_path / "private-name.db"
    with TestClient(create_app(db), base_url="http://localhost") as client:
        assert client.get("/api/health").status_code == 200
        caplog.set_level(logging.INFO, logger="enterpriseiq.readiness")
        for _ in range(2):
            r = client.get("/api/ready")
            assert r.status_code == 503
            assert r.json() == {"status": "not_ready", "database": "database_unavailable", "model_checked": False}
            assert r.headers["cache-control"] == "no-store"
        assert not db.exists()
        assert caplog.text.count("dataset_readiness=database_unavailable") == 1
        assert "private-name" not in caplog.text


def test_unknown_or_invalid_schema_is_not_ready(tmp_path):
    db = tmp_path / "existing.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("CREATE TABLE orders(x)")
    with TestClient(create_app(db), base_url="http://localhost") as client:
        assert client.get("/api/ready").json()["database"] == "schema_missing"


def test_empty_db_and_invalid_file_are_not_ready(tmp_path):
    db = initialize_database(tmp_path / "empty.db")
    with TestClient(create_app(db), base_url="http://localhost") as client:
        assert client.get("/api/ready").json()["database"] == "dataset_empty"
    invalid = tmp_path / "not-a-db"
    invalid.write_text("private file")
    with TestClient(create_app(invalid), base_url="http://localhost") as client:
        r = client.get("/api/ready")
        assert r.status_code == 503
        assert "private file" not in r.text
