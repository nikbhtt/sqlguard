# sqlguard

![tests](https://github.com/nikbhtt/sqlguard/actions/workflows/tests.yml/badge.svg)

**Let people ask your database questions in plain English, without letting an LLM run whatever SQL it likes.**

"Chat with your data" demos usually pass the model's SQL straight to the database. In production that's a risk. One bad completion can drop a table, read files off the server, dump personal data or return ten million rows. sqlguard puts a strict, testable gate between the LLM and the database.

```
question ──► LLM ──► SQL ──► validator ──► read-only DuckDB ──► rows
                       ▲          │ rejected / DB error
                       └──────────┘ (fed back for one retry)
```

## What the guardrails enforce

| Rule | How |
|---|---|
| Exactly one read-only `SELECT` | The SQL is parsed into an AST with sqlglot, not matched with regex. Any INSERT, UPDATE, DELETE, DROP, CREATE, COPY, ATTACH, PRAGMA or SET is rejected. |
| Only allow-listed tables | Every table reference is checked, including inside CTEs, joins and subqueries. |
| No system catalogs | `information_schema`, `duckdb_*` and `pg_*` are blocked. |
| No file or environment access | `read_csv`, `read_parquet`, `glob`, `getenv` and similar functions are blocked. DuckDB external access is also turned off. |
| Restricted columns | Columns such as `email` and `phone` never appear in the prompt and can't be selected. `SELECT *` is refused on tables that have restricted columns, while `COUNT(*)` is fine. |
| Bounded results | A `LIMIT` is added or tightened automatically. UNIONs are capped as a whole. |
| Read-only connection and timeout | Even if a check were bypassed, the connection can't write, and long queries are interrupted. |

When the validator rejects a query, or the database returns an error, the reason goes back to the LLM for one corrected attempt. If the question can't be answered from the tables, the model is told to say so instead of guessing.

## Quick start

```bash
pip install -r requirements.txt openai
python examples/make_shop_db.py examples/shop.duckdb      # synthetic shop data
export OPENAI_API_KEY=...
python -m sqlguard.cli --db examples/shop.duckdb "Top 5 customers by total spend?"
```

HTTP API:

```bash
SQLGUARD_DB=examples/shop.duckdb uvicorn --factory sqlguard.api:app_from_env
curl -s localhost:8000/ask -H 'content-type: application/json' \
     -d '{"question": "Revenue by product category this year?"}'
```

The response contains `ok`, `sql` (the exact query that ran), `columns`, `rows`, `attempts`, `error` and `elapsed_ms`.

## Using it in your code

```python
from sqlguard.agent import SQLAgent
from sqlguard.llm import OpenAILLM
from sqlguard.validator import Policy

policy = Policy(allowed_tables={"orders", "products", "customers"}, max_rows=200,
                denied_columns={"customers": {"email", "phone"}})
agent = SQLAgent("warehouse.duckdb", OpenAILLM("gpt-4o-mini"), policy)
answer = agent.ask("Which city ordered the most fitness products?")
```

Any object with `complete(system, user) -> str` can be the LLM, so Claude, a local model or Azure OpenAI all work. `validate()` can also be used on its own in front of Postgres or Snowflake by setting the sqlglot dialect.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

There are 24 tests, and they run offline with a scripted LLM. They cover write attempts, multiple statements, system tables, file-reading functions, restricted columns, row caps, joins and CTEs, the retry-on-rejection loop, recovery from database errors, the "can't answer" case and the HTTP API.

## Layout

```
sqlguard/
  validator.py  AST-based SQL policy checks
  schema.py     schema + sample values for the prompt (restricted columns hidden)
  llm.py        LLM protocol, OpenAI adapter, scripted LLM for tests
  agent.py      ask → validate → run read-only → retry with feedback
  api.py        FastAPI app
  cli.py        command line
examples/make_shop_db.py   synthetic demo database
```

## Limits

The validator reduces risk. It is not a substitute for database permissions. In production, also connect with a database user that can read only the tables you expose.
