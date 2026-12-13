"""Question -> SQL -> validated -> executed read-only -> answer."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import duckdb

from .llm import LLM, extract_sql
from .schema import describe
from .validator import Policy, UnsafeQuery, validate

SYSTEM_PROMPT = """You translate questions into a single DuckDB SQL SELECT query.
Rules: use only the tables and columns listed; never modify data; return only SQL in a ```sql block.
If the question cannot be answered from these tables, return exactly: CANNOT_ANSWER"""


@dataclass
class Answer:
    question: str
    sql: str | None
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    attempts: int = 0
    error: str | None = None
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return self.error is None


class SQLAgent:
    def __init__(self, db_path: str, llm: LLM, policy: Policy, max_attempts: int = 2, timeout_s: float = 10):
        # read_only stops writes even if a check were ever bypassed.
        self.con = duckdb.connect(db_path, read_only=True)
        self.con.execute("SET enable_external_access = false")
        self.llm = llm
        self.policy = policy
        self.max_attempts = max_attempts
        self.timeout_s = timeout_s
        self.schema_text = describe(self.con, sorted(policy.allowed_tables), hidden=policy.denied_columns)

    def ask(self, question: str) -> Answer:
        start = time.monotonic()
        ans = Answer(question=question, sql=None)
        feedback = ""
        for attempt in range(1, self.max_attempts + 1):
            ans.attempts = attempt
            prompt = f"Schema:\n{self.schema_text}\n\nQuestion: {question}{feedback}"
            raw = extract_sql(self.llm.complete(SYSTEM_PROMPT, prompt))
            if raw.strip().upper() == "CANNOT_ANSWER":
                ans.error = "The question can't be answered from the available tables."
                break
            try:
                safe = validate(raw, self.policy)
            except UnsafeQuery as e:
                ans.sql, ans.error = raw, f"rejected: {e}"
                feedback = f"\n\nYour previous SQL was rejected ({e}). Write a corrected query."
                continue
            ans.sql = safe
            try:
                cur = self._run(safe)
                ans.columns = [d[0] for d in cur.description]
                ans.rows = cur.fetchall()
                ans.error = None
                break
            except duckdb.Error as e:
                ans.error = f"database error: {str(e).splitlines()[0]}"
                feedback = f"\n\nYour previous SQL failed with: {ans.error}. Write a corrected query."
        ans.elapsed_ms = int((time.monotonic() - start) * 1000)
        return ans

    def _run(self, sql: str):
        import threading

        timer = threading.Timer(self.timeout_s, self.con.interrupt)
        timer.start()
        try:
            return self.con.execute(sql)
        finally:
            timer.cancel()
