"""Build a small synthetic shop database: python examples/make_shop_db.py examples/shop.duckdb"""
import random
import sys
from datetime import date, timedelta

import duckdb


def build(path: str, seed: int = 7) -> None:
    rnd = random.Random(seed)
    con = duckdb.connect(path)
    con.execute("DROP TABLE IF EXISTS orders; DROP TABLE IF EXISTS customers; DROP TABLE IF EXISTS products;")
    con.execute("CREATE TABLE customers(id INTEGER, name VARCHAR, city VARCHAR, email VARCHAR, phone VARCHAR, joined DATE)")
    con.execute("CREATE TABLE products(id INTEGER, name VARCHAR, category VARCHAR, price DECIMAL(10,2))")
    con.execute("CREATE TABLE orders(id INTEGER, customer_id INTEGER, product_id INTEGER, qty INTEGER, order_date DATE)")
    cities = ["Delhi", "Mumbai", "Pune", "Bengaluru", "Jaipur"]
    first = ["Asha", "Ravi", "Meera", "Kabir", "Ishaan", "Zoya", "Arjun", "Nina", "Vikram", "Tara"]
    for i in range(1, 41):
        n = f"{rnd.choice(first)} {chr(65 + i % 26)}."
        con.execute("INSERT INTO customers VALUES (?,?,?,?,?,?)",
                    [i, n, rnd.choice(cities), f"user{i}@example.com", f"+91-90000{i:05d}",
                     date(2025, 1, 1) + timedelta(days=rnd.randint(0, 600))])
    cats = {"Electronics": (999, 49999), "Books": (199, 1499), "Home": (299, 9999), "Fitness": (499, 19999)}
    pid = 0
    for cat, (lo, hi) in cats.items():
        for k in range(5):
            pid += 1
            con.execute("INSERT INTO products VALUES (?,?,?,?)", [pid, f"{cat} item {k + 1}", cat, rnd.randint(lo, hi)])
    for oid in range(1, 501):
        con.execute("INSERT INTO orders VALUES (?,?,?,?,?)",
                    [oid, rnd.randint(1, 40), rnd.randint(1, pid), rnd.randint(1, 4),
                     date(2026, 1, 1) + timedelta(days=rnd.randint(0, 340))])
    con.close()


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "examples/shop.duckdb")
