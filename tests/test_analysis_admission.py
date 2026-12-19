from concurrent.futures import ThreadPoolExecutor
from threading import Event

from fastapi.testclient import TestClient

from src.api.app import create_app
from src.config import Settings


USER = "staging-test"
PASSWORD = "synthetic-password-only-2026"


class ControlledAnalysis:
    def __init__(self):
        self.entered = Event()
        self.release = Event()

    def ask(self, question, route):
        if question == "hold":
            self.entered.set()
            if not self.release.wait(timeout=5):
                raise RuntimeError("test release not signaled")
        elif question == "fail":
            raise RuntimeError("controlled test failure")
        return {"route": route, "status": "ok"}


def test_private_capacity_rejects_excess_work_and_recovers():
    worker = ControlledAnalysis()
    config = Settings(_env_file=None, api_access_profile="private_staging",
                      staging_username=USER, staging_password=PASSWORD)
    app = create_app(engine=worker, access_settings=config)
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50001),
                    raise_server_exceptions=False) as client:
        def ask(question):
            return client.post("/api/ask", auth=(USER, PASSWORD),
                               json={"question": question, "route": "rag"})
        with ThreadPoolExecutor(max_workers=1) as pool:
            active = pool.submit(ask, "hold")
            try:
                assert worker.entered.wait(timeout=3)
                busy = ask("second")
                assert busy.status_code == 503
                assert busy.headers["retry-after"] == "1"
                assert busy.headers["cache-control"] == "no-store"
                assert client.get("/api/health", auth=(USER, PASSWORD)).status_code == 200
            finally:
                worker.release.set()
            assert active.result(timeout=3).status_code == 200
        assert ask("again").status_code == 200
        assert ask("fail").status_code == 500
        assert ask("after failure").status_code == 200
