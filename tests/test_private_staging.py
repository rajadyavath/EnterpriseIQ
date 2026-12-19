from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from src.api.app import create_app
from src.config import Settings
from src.database.connection import initialize_database

USERNAME = "staging-test"
PASSWORD = "synthetic-password-only-2026"


def config(**changes):
    return Settings(**{"_env_file": None, "api_access_profile": "private_staging",
                       "staging_username": USERNAME, "staging_password": PASSWORD, **changes})


@pytest.mark.parametrize("field,value", [
    ("staging_username", None),
    ("staging_username", "bad:name"),
    ("staging_password", None),
    ("staging_password", "short"),
])
def test_private_config_fails_closed(field, value):
    with pytest.raises(RuntimeError):
        create_app(access_settings=config(**{field: value}))


def test_unknown_profile_rejected_without_fallback():
    with pytest.raises(ValidationError):
        config(api_access_profile="private-stgaing")


def test_private_profile_protects_static_and_api_before_validation(tmp_path, caplog):
    db = initialize_database(tmp_path / "synthetic.db")
    api = create_app(db, access_settings=config())
    with TestClient(api, base_url="http://localhost", client=("127.0.0.1", 50001)) as client:
        for url in ("/", "/dashboard/", "/api/kpis", "/api/anomalies", "/api/health", "/api/ready", "/docs", "/openapi.json"):
            r = client.get(url)
            assert r.status_code == 401
            assert r.headers["www-authenticate"].startswith("Basic realm=")
            assert r.headers["cache-control"] == "no-store"
        assert client.post("/api/ask", content="not JSON").status_code == 401
        assert client.get("/api/kpis", headers={"Authorization": "Basic !invalid!"}).status_code == 401
        assert client.get("/api/kpis", auth=(USERNAME, "wrong")).status_code == 401
        assert client.get("/api/kpis", auth=("wrong", PASSWORD)).status_code == 401
        for url in ("/", "/dashboard/", "/api/kpis", "/api/anomalies", "/api/health"):
            good = client.get(url, auth=(USERNAME, PASSWORD))
            assert good.status_code == 200
            assert good.headers["cache-control"] == "no-store"
        assert client.get("/api/health", auth=(USERNAME, PASSWORD)).json()["mode"] == "private_staging"
        assert client.get("/openapi.json", auth=(USERNAME, PASSWORD)).status_code == 404
        assert client.post("/api/ask", auth=(USERNAME, PASSWORD), content="not JSON").status_code == 415
    assert PASSWORD not in caplog.text


def test_remote_peer_is_rejected_even_with_credentials():
    api = create_app(access_settings=config())
    with TestClient(api, base_url="http://localhost", client=("192.0.2.8", 50002)) as client:
        assert client.get("/api/health", auth=(USERNAME, PASSWORD)).status_code == 403


def test_unexpected_host_is_rejected_before_challenge():
    api = create_app(access_settings=config())
    with TestClient(api, base_url="http://not-local.test", client=("127.0.0.1", 50002)) as client:
        r = client.get("/api/health")
        assert r.status_code == 403
        assert "www-authenticate" not in r.headers


def test_local_demo_remains_unauthenticated():
    api = create_app(access_settings=Settings(_env_file=None, api_access_profile="local_demo"))
    with TestClient(api, base_url="http://localhost") as client:
        assert client.get("/api/health").json()["mode"] == "local"
        assert client.get("/dashboard/").status_code == 200
        assert client.get("/openapi.json").status_code == 200
