"""Local, same-origin EnterpriseIQ API and static dashboard."""
import logging
import sqlite3
from ipaddress import ip_address
from secrets import compare_digest
from threading import BoundedSemaphore, Lock
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBasic
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, RedirectResponse

from src.agents.workflow import EnterpriseAgent
from src.api.readiness import database_readiness
from src.analytics.business import get_kpis, get_order_anomalies
from src.config import PROJECT_ROOT, Settings, settings


_READINESS_LOG = logging.getLogger("enterpriseiq.readiness")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=1200)
    route: Literal["auto", "sql", "rag", "hybrid"] = "auto"

    @field_validator("question")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Question cannot be blank")
        return value.strip()


def create_app(
    database_path: Path | None = None,
    *,
    engine: EnterpriseAgent | None = None,
    access_settings: Settings | None = None,
):
    config = access_settings or settings
    private = config.api_access_profile == "private_staging"
    basic = HTTPBasic(realm="EnterpriseIQ Private Staging", auto_error=False)
    if private:
        user = config.staging_username.get_secret_value() if config.staging_username else ""
        password = config.staging_password.get_secret_value() if config.staging_password else ""
        if not user or ":" in user or not user.isascii() or not user.isprintable() or user != user.strip():
            raise RuntimeError("Private staging requires a valid staging username")
        if len(password) < 24 or not password.isascii() or not password.isprintable() or password != password.strip():
            raise RuntimeError("Private staging requires a printable ASCII password of at least 24 characters")
        expected_user = user.encode("ascii")
        expected_password = password.encode("ascii")

    def rejection(status: int = 401) -> JSONResponse:
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if status == 401:
            headers["WWW-Authenticate"] = 'Basic realm="EnterpriseIQ Private Staging"'
        detail = "Authentication required" if status == 401 else "Loopback connection required"
        return JSONResponse({"detail": detail}, status_code=status, headers=headers)

    @lru_cache(maxsize=1)
    def get_agent():
        return engine if engine is not None else EnterpriseAgent(database_path)

    @asynccontextmanager
    async def lifespan(application):
        # Initialize once, not once per competing request. No LLM call occurs here.
        get_agent()
        yield

    api = FastAPI(
        title="EnterpriseIQ",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if private else "/docs",
        redoc_url=None if private else "/redoc",
        openapi_url=None if private else "/openapi.json",
    )
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])

    @api.middleware("http")
    async def local_headers(request: Request, call_next):
        if private:
            # Use the actual ASGI peer, never a request's raw forwarded headers.
            try:
                loopback = request.client is not None and ip_address(request.client.host).is_loopback
                host = request.headers.get("host", "").lower()
                host_ok = host in {"localhost", "127.0.0.1", "[::1]"} or (
                    host.rpartition(":")[0] in {"localhost", "127.0.0.1", "[::1]"}
                    and host.rpartition(":")[2].isascii()
                    and host.rpartition(":")[2].isdigit()
                )
            except ValueError:
                loopback, host_ok = False, False
            if not loopback or not host_ok:
                return rejection(403)
            try:
                credentials = await basic(request)
            except HTTPException:
                return rejection()
            if credentials is None:
                return rejection()
            valid_user = compare_digest(credentials.username.encode("ascii"), expected_user)
            valid_password = compare_digest(credentials.password.encode("ascii"), expected_password)
            if not (valid_user and valid_password):
                return rejection()
        if request.method == "POST" and request.url.path == "/api/ask":
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                return JSONResponse(
                    {"detail": "Expected application/json"}, status_code=415,
                    headers={"Cache-Control": "no-store"},
                )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if private or request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/dashboard"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self'; script-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            )
        return response

    @api.get("/api/health")
    def health():
        return {"status": "ok", "mode": "private_staging" if private else "local", "model_checked": False}

    readiness_lock = Lock()
    readiness_state = None

    @api.get("/api/ready")
    def ready():
        nonlocal readiness_state
        state = database_readiness(Path(database_path or config.resolved_database_path))
        with readiness_lock:
            if state != readiness_state:
                _READINESS_LOG.log(
                    logging.INFO if state == "ready" else logging.WARNING,
                    "dataset_readiness=%s",
                    state,
                )
                readiness_state = state
        return JSONResponse(
            {"status": "ready" if state == "ready" else "not_ready",
             "database": state, "model_checked": False},
            status_code=200 if state == "ready" else 503,
        )

    def report(function, start, end):
        try:
            return function(database_path, start_date=start, end_date=end)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except sqlite3.Error as error:
            raise HTTPException(status_code=503, detail="Local database unavailable") from error

    @api.get("/api/kpis")
    def kpis(start_date: str | None = Query(default=None, max_length=10),
             end_date: str | None = Query(default=None, max_length=10)):
        return report(get_kpis, start_date, end_date)

    @api.get("/api/anomalies")
    def anomalies(start_date: str | None = Query(default=None, max_length=10),
                  end_date: str | None = Query(default=None, max_length=10)):
        return report(get_order_anomalies, start_date, end_date)

    analysis_slot = BoundedSemaphore(1)

    @api.post("/api/ask")
    def ask(payload: Question):
        if not private:
            return get_agent().ask(payload.question, payload.route)
        # Keep the slot inside the synchronous worker until actual analysis exits.
        # A client losing its connection must not admit a second running analysis.
        if not analysis_slot.acquire(blocking=False):
            return JSONResponse(
                {"detail": "Analysis capacity is busy. Try again shortly."},
                status_code=503,
                headers={"Retry-After": "1"},
            )
        try:
            return get_agent().ask(payload.question, payload.route)
        finally:
            analysis_slot.release()

    if private:
        @api.get("/", include_in_schema=False)
        def staging_dashboard():
            # Challenge at URL root so browser Basic credentials cover same-origin API requests.
            return RedirectResponse("/dashboard/")

    api.mount("/dashboard", StaticFiles(directory=PROJECT_ROOT / "frontend", html=True), name="dashboard")
    return api


app = create_app()
