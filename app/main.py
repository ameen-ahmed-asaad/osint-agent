"""FastAPI application factory."""
from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent.investigator import Investigator
from app.agent.orchestrator import Agent
from app.api.routes import router
from app.config import settings
from app.connectors.registry import build_connectors
from app.llm.client import LLMClient
from app.storage.db import Database
from app.storage.repository import Repository

STATIC = Path(__file__).parent / "static"


@dataclass
class Services:
    repo: Repository
    connectors: dict
    investigator: Investigator
    llm: LLMClient
    agent: Agent


def create_app(db_path=None, transport=None, llm: LLMClient | None = None) -> FastAPI:
    repo = Repository(Database(db_path or settings.db_path), store_raw=settings.store_raw_responses)
    connectors = build_connectors(transport)
    investigator = Investigator(repo, connectors)
    llm = llm or LLMClient()
    @asynccontextmanager
    async def lifespan(_app):
        repo.purge_older_than(settings.retention_days)  # data-retention policy on every start
        yield

    app = FastAPI(title="OSINT Intelligence Agent", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)
    app.state.services = Services(repo, connectors, investigator, llm, Agent(repo, investigator, llm))

    @app.middleware("http")
    async def security(request: Request, call_next):
        if settings.access_token and request.url.path.startswith("/api"):
            supplied = request.headers.get("X-Access-Token", "")
            if not hmac.compare_digest(supplied, settings.access_token):
                return JSONResponse({"detail": "Access token required"}, status_code=401)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'")
        return resp

    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    return app


app = create_app()
