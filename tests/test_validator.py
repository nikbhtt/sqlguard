import pytest

from sqlguard.validator import Policy, UnsafeQuery, validate

P = Policy({"customers", "orders", "products"}, max_rows=100,
           denied_columns={"customers": {"email", "phone"}})


def ok(sql):
    return validate(sql, P)


def bad(sql, match):
    with pytest.raises(UnsafeQuery, match=match):
        validate(sql, P)


def test_plain_select_gets_limit():
    assert ok("SELECT name, city FROM customers").endswith("LIMIT 100")


def test_existing_small_limit_kept_and_big_limit_capped():
    assert ok("SELECT id FROM orders LIMIT 5").endswith("LIMIT 5")
    assert ok("SELECT id FROM orders LIMIT 100000").endswith("LIMIT 100")


def test_joins_ctes_and_aggregates_allowed():
    sql = """WITH rev AS (
               SELECT o.customer_id, SUM(o.qty * p.price) AS revenue
               FROM orders o JOIN products p ON p.id = o.product_id GROUP BY 1)
             SELECT c.name, rev.revenue FROM rev JOIN customers c ON c.id = rev.customer_id
             ORDER BY revenue DESC LIMIT 5"""
    assert "LIMIT 5" in ok(sql)


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders", "DROP TABLE orders", "UPDATE products SET price = 0",
    "INSERT INTO orders VALUES (1,1,1,1,'2026-01-01')", "CREATE TABLE x AS SELECT 1",
])
def test_writes_rejected(sql):
    bad(sql, "not allowed|only SELECT")


def test_multiple_statements_rejected():
    bad("SELECT 1 FROM orders; DROP TABLE orders", "exactly one statement")


def test_unknown_and_system_tables_rejected():
    bad("SELECT * FROM salaries", "not allowed")
    bad("SELECT * FROM information_schema.tables", "system table")
    bad("SELECT * FROM duckdb_settings()", "not allowed")


def test_file_reading_functions_rejected():
    bad("SELECT * FROM read_csv('/etc/passwd')", "not allowed")
    bad("SELECT getenv('HOME') FROM orders", "not allowed")


def test_restricted_columns_rejected_including_star():
    bad("SELECT email FROM customers", "restricted")
    bad("SELECT c.phone FROM customers c", "restricted")
    bad("SELECT * FROM customers", "SELECT \\*")
    assert ok("SELECT * FROM orders")  # no restricted columns there


def test_union_is_capped_as_a_whole():
    out = ok("SELECT id FROM orders UNION ALL SELECT id FROM products")
    assert out.upper().endswith("LIMIT 100")


def test_garbage_rejected():
    bad("", "empty")
    bad("SELEC name FROM", "parse|only SELECT")


def test_count_star_is_fine_on_restricted_table():
    assert ok("SELECT COUNT(*) FROM customers")
    bad("SELECT c.* FROM customers c", "SELECT \\*|restricted")
