"""Private Linux/macOS loopback smoke with ephemeral credentials and synthetic data."""
import argparse
import base64
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler

from src.data_engineering.config import load_dataset_config
from src.data_engineering.exporter import export_dataset
from src.data_engineering.ingestion import ingest_snapshot
from src.data_engineering.transactions import TransactionGenerator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admission", action="store_true", help="Also run a deterministic concurrency rehearsal")
    options = parser.parse_args()
    with TemporaryDirectory(prefix="enterpriseiq-staging-") as scratch, socket.socket() as bound:
        root = Path(scratch)
        source = root / "synthetic.db"
        config = load_dataset_config()
        export_dataset(TransactionGenerator(config).generate_full_dataset(), config, root / "raw")
        result = ingest_snapshot(root / "raw", source)

        secret = secrets.token_urlsafe(32)
        username = "localhost-check"
        env = {**os.environ, "DATABASE_PATH": str(source), "API_ACCESS_PROFILE": "private_staging",
               "STAGING_USERNAME": username, "STAGING_PASSWORD": secret}
        auth = "Basic " + base64.b64encode(f"{username}:{secret}".encode()).decode()
        bound.bind(("127.0.0.1", 0))
        port = bound.getsockname()[1]
        opener = build_opener(ProxyHandler({}))

        def get(path, authorization=None, *, question=None):
            body = None if question is None else json.dumps({"question": question, "route": "rag"}).encode()
            req = Request(f"http://127.0.0.1:{port}{path}", data=body)
            if body:
                req.add_header("Content-Type", "application/json")
            if authorization:
                req.add_header("Authorization", authorization)
            try:
                return opener.open(req, timeout=9 if body else 2)
            except HTTPError as e:
                return e

        run_listener = """
import socket, sys, time, uvicorn
from pathlib import Path
app = "src.api.app:app"
if len(sys.argv) == 3:
    from src.agents.workflow import EnterpriseAgent
    from src.api.app import create_app
    from src.config import settings
    scratch = Path(sys.argv[2])
    class ControlledAgent(EnterpriseAgent):
        def ask(self, question, route):
            if question == "Smoke hold: What is the return window policy?":
                (scratch / "analysis-entered").touch()
                deadline = time.monotonic() + 6
                while not (scratch / "analysis-release").exists():
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Admission smoke fixture was not released")
                    time.sleep(0.02)
                question = "What is the return window policy?"
            return super().ask(question, route)
    app = create_app(engine=ControlledAgent(settings.resolved_database_path))
with socket.socket(fileno=int(sys.argv[1])) as listener:
    config = uvicorn.Config(app, proxy_headers=False, access_log=False)
    uvicorn.Server(config).run(sockets=[listener])
"""
        args = [sys.executable, "-c", run_listener, str(bound.fileno())]
        if options.admission:
            args.append(str(root))
        with subprocess.Popen(args, env=env, pass_fds=(bound.fileno(),)) as worker:
            try:
                deadline = time.monotonic() + 20
                while True:
                    try:
                        with get("/api/health") as response:
                            assert response.code == 401
                        break
                    except URLError:
                        if time.monotonic() > deadline or worker.poll() is not None:
                            raise
                        time.sleep(0.1)
                for path, token, status in [
                    ("/api/kpis", None, 401), ("/dashboard/", None, 401), ("/api/ready", None, 401),
                    ("/api/kpis", "Basic wrong", 401), ("/", auth, 200),
                    ("/api/health", auth, 200), ("/api/kpis", auth, 200), ("/api/ready", auth, 200),
                    ("/openapi.json", auth, 404),
                ]:
                    with get(path, token) as response:
                        assert response.code == status, (path, response.code, status)
                        if path == "/api/kpis" and status == 200:
                            assert json.load(response)["gross_order_paise"] > 0
                # In the disposable fixture only, make the data file unavailable.
                paused = root / "synthetic.paused"
                source.rename(paused)
                try:
                    with get("/api/ready", auth) as down:
                        assert down.code == 503
                        assert json.load(down)["database"] == "database_unavailable"
                    with get("/api/health", auth) as live:
                        assert live.code == 200
                finally:
                    paused.rename(source)
                with get("/api/ready", auth) as recovered:
                    assert recovered.code == 200
                print(f"Real loopback HTTP staging smoke passed over {result['total_records']:,} synthetic records.")
                print("Readiness 200 -> 503 -> 200 during dataset outage; liveness stayed 200.")
                if options.admission:
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        active = pool.submit(get, "/api/ask", auth,
                                             question="Smoke hold: What is the return window policy?")
                        try:
                            deadline = time.monotonic() + 4
                            while not (root / "analysis-entered").exists():
                                if active.done() or time.monotonic() >= deadline:
                                    raise RuntimeError("Admission smoke did not enter test analysis")
                                time.sleep(0.02)
                            with get("/api/ask", auth, question="What is the return window policy?") as busy:
                                assert busy.code == 503 and busy.headers["Retry-After"] == "1"
                            with get("/api/health", auth) as alive:
                                assert alive.code == 200
                        finally:
                            (root / "analysis-release").touch()
                        with active.result(timeout=8) as served:
                            assert served.code == 200 and json.load(served)["status"] == "ok"
                    with get("/api/ask", auth, question="What is the return window policy?") as resumed:
                        assert resumed.code == 200 and json.load(resumed)["status"] == "ok"
                    print("Analysis admission: excess 503/Retry-After, health 200, then genuine RAG 200 after release.")
            finally:
                worker.terminate()
                try:
                    worker.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait(timeout=5)


if __name__ == "__main__":
    main()
