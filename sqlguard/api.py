"""HTTP API: POST /ask {"question": "..."}"""
from __future__ import annotations

import os

from fastapi import FastAPI
from pydantic import BaseModel

from .agent import SQLAgent
from .validator import Policy


class AskIn(BaseModel):
    question: str


def create_app(agent: SQLAgent) -> FastAPI:
    app = FastAPI(title="sqlguard", version="0.1.0")

    @app.get("/health")
    def health():
        return {"status": "ok", "tables": sorted(agent.policy.allowed_tables)}

    @app.post("/ask")
    def ask(body: AskIn):
        a = agent.ask(body.question)
        return {"ok": a.ok, "sql": a.sql, "columns": a.columns, "rows": [list(r) for r in a.rows],
                "attempts": a.attempts, "error": a.error, "elapsed_ms": a.elapsed_ms}

    return app


def app_from_env() -> FastAPI:  # uvicorn --factory sqlguard.api:app_from_env
    from .llm import OpenAILLM

    tables = set(os.environ.get("SQLGUARD_TABLES", "customers,orders,products").split(","))
    policy = Policy(allowed_tables=tables, denied_columns={"customers": {"email", "phone"}})
    return create_app(SQLAgent(os.environ.get("SQLGUARD_DB", "examples/shop.duckdb"), OpenAILLM(), policy))
