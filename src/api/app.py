"""Local, same-origin EnterpriseIQ API and static dashboard."""
import sqlite3
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse

from src.agents.workflow import EnterpriseAgent
from src.analytics.business import get_kpis, get_order_anomalies
from src.config import PROJECT_ROOT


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


def create_app(database_path: Path | None = None, *, engine: EnterpriseAgent | None = None):
    @lru_cache(maxsize=1)
    def get_agent():
        return engine if engine is not None else EnterpriseAgent(database_path)

    @asynccontextmanager
    async def lifespan(application):
        # Initialize once, not once per competing request. No LLM call occurs here.
        get_agent()
        yield

    api = FastAPI(title="EnterpriseIQ", version="0.1.0", lifespan=lifespan)
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])

    @api.middleware("http")
    async def local_headers(request: Request, call_next):
        if request.method == "POST" and request.url.path == "/api/ask":
            content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                return JSONResponse({"detail": "Expected application/json"}, status_code=415)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/dashboard"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; style-src 'self'; script-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            )
        return response

    @api.get("/api/health")
    def health():
        return {"status": "ok", "mode": "local", "model_checked": False}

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

    @api.post("/api/ask")
    def ask(payload: Question):
        return get_agent().ask(payload.question, payload.route)

    api.mount("/dashboard", StaticFiles(directory=PROJECT_ROOT / "frontend", html=True), name="dashboard")
    return api


app = create_app()
