"""python -m sqlguard.cli --db examples/shop.duckdb "Top 5 customers by revenue?" """
from __future__ import annotations

import argparse
import sys

from .agent import SQLAgent
from .llm import OpenAILLM
from .validator import Policy


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ask a DuckDB database questions in plain English.")
    ap.add_argument("question")
    ap.add_argument("--db", default="examples/shop.duckdb")
    ap.add_argument("--tables", default="customers,orders,products")
    ap.add_argument("--hide", action="append", default=["customers.email", "customers.phone"],
                    help="table.column to keep away from the LLM (repeatable)")
    ap.add_argument("--model", default="gpt-4o-mini")
    args = ap.parse_args(argv)

    denied: dict[str, set[str]] = {}
    for item in args.hide:
        t, c = item.split(".", 1)
        denied.setdefault(t, set()).add(c)
    agent = SQLAgent(args.db, OpenAILLM(args.model), Policy(set(args.tables.split(",")), denied_columns=denied))
    a = agent.ask(args.question)
    print(f"SQL: {a.sql}\n")
    if not a.ok:
        print(f"Error: {a.error}")
        return 1
    print(" | ".join(a.columns))
    for r in a.rows:
        print(" | ".join(str(v) for v in r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
