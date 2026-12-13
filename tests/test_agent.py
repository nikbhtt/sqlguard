import duckdb
from fastapi.testclient import TestClient

from sqlguard.agent import SQLAgent
from sqlguard.api import create_app
from sqlguard.llm import ScriptedLLM, extract_sql
from sqlguard.validator import Policy

POLICY = Policy({"customers", "orders", "products"}, max_rows=50,
                denied_columns={"customers": {"email", "phone"}})


def agent(db, replies):
    return SQLAgent(db, ScriptedLLM(replies), POLICY)


def test_answers_question(shop_db):
    a = agent(shop_db, ["```sql\nSELECT category, COUNT(*) AS n FROM products GROUP BY 1 ORDER BY 1\n```"]).ask("How many products per category?")
    assert a.ok and a.attempts == 1
    assert a.columns == ["category", "n"]
    assert dict(a.rows) == {"Books": 5, "Electronics": 5, "Fitness": 5, "Home": 5}


def test_rejected_sql_is_fed_back_and_retried(shop_db):
    llm = ScriptedLLM(["SELECT email FROM customers", "SELECT name FROM customers ORDER BY id LIMIT 3"])
    a = SQLAgent(shop_db, llm, POLICY).ask("Who are the first customers?")
    assert a.ok and a.attempts == 2 and len(a.rows) == 3
    assert "rejected" in llm.calls[1] and "restricted" in llm.calls[1]


def test_database_error_is_retried(shop_db):
    a = agent(shop_db, ["SELECT nonexistent FROM orders", "SELECT COUNT(*) FROM orders"]).ask("How many orders?")
    assert a.ok and a.rows == [(500,)] and a.attempts == 2


def test_gives_up_after_max_attempts(shop_db):
    a = agent(shop_db, ["DROP TABLE orders"]).ask("delete everything")
    assert not a.ok and "rejected" in a.error and a.attempts == 2
    con = duckdb.connect(shop_db, read_only=True)
    assert con.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 500


def test_cannot_answer(shop_db):
    a = agent(shop_db, ["CANNOT_ANSWER"]).ask("What is the weather?")
    assert not a.ok and "can't be answered" in a.error


def test_schema_prompt_hides_restricted_columns(shop_db):
    ag = agent(shop_db, ["SELECT 1 FROM orders"])
    assert "TABLE customers(" in ag.schema_text and "city" in ag.schema_text
    assert "email" not in ag.schema_text and "phone" not in ag.schema_text


def test_row_cap_applied(shop_db):
    a = agent(shop_db, ["SELECT id FROM orders"]).ask("all orders")
    assert a.ok and len(a.rows) == 50 and a.sql.endswith("LIMIT 50")


def test_extract_sql_handles_fences_and_plain_text():
    assert extract_sql("Here you go:\n```sql\nSELECT 1\n```\nThanks") == "SELECT 1"
    assert extract_sql("SELECT 2") == "SELECT 2"


def test_http_api(shop_db):
    client = TestClient(create_app(agent(shop_db, ["SELECT COUNT(*) AS n FROM customers"])))
    assert client.get("/health").json()["tables"] == ["customers", "orders", "products"]
    body = client.post("/ask", json={"question": "How many customers?"}).json()
    assert body["ok"] and body["rows"] == [[40]] and body["columns"] == ["n"]
