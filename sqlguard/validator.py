"""Static checks on LLM-written SQL before it touches the database.

The rules are deliberately strict: a single read-only SELECT over allow-listed tables,
no file/system functions, and a bounded row count.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

# Functions that can read files, reach the network or inspect the engine.
BLOCKED_FUNCTIONS = {
    "read_csv", "read_csv_auto", "read_parquet", "read_json", "read_json_auto", "read_text",
    "read_blob", "glob", "sniff_csv", "parquet_scan", "csv_scan", "json_scan",
    "duckdb_settings", "duckdb_tables", "duckdb_columns", "duckdb_functions",
    "duckdb_extensions", "pragma_table_info", "current_setting", "getenv",
    "pg_sleep", "sleep",
}
BLOCKED_SCHEMAS = {"information_schema", "pg_catalog", "duckdb_catalog", "system", "temp"}


class UnsafeQuery(ValueError):
    """Raised when SQL breaks a guardrail. The message is safe to show the LLM for a retry."""


@dataclass
class Policy:
    allowed_tables: set[str]
    max_rows: int = 200
    denied_columns: dict[str, set[str]] = field(default_factory=dict)  # table -> columns never to expose

    def __post_init__(self):
        self.allowed_tables = {t.lower() for t in self.allowed_tables}
        self.denied_columns = {t.lower(): {c.lower() for c in cols} for t, cols in self.denied_columns.items()}


def validate(sql: str, policy: Policy, dialect: str = "duckdb") -> str:
    """Return a safe, normalised version of `sql` or raise UnsafeQuery."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeQuery("empty query")
    try:
        statements = sqlglot.parse(sql, read=dialect)
    except sqlglot.errors.ParseError as e:
        raise UnsafeQuery(f"could not parse SQL: {str(e).splitlines()[0]}") from None
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise UnsafeQuery("exactly one statement is allowed")
    tree = statements[0]

    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeQuery(f"only SELECT queries are allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
                             exp.Command, exp.Copy, exp.Attach, exp.Pragma, exp.Set)):
            raise UnsafeQuery(f"{node.key.upper()} is not allowed")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    alias_to_table: dict[str, str] = {}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        schema = (table.db or "").lower()
        if schema in BLOCKED_SCHEMAS or name.startswith(("duckdb_", "sqlite_", "pg_")):
            raise UnsafeQuery(f"system table {table.sql()} is not allowed")
        if isinstance(table.this, (exp.Anonymous, exp.Func)) or not name:
            raise UnsafeQuery("table functions are not allowed")
        if name in cte_names:
            continue
        if name not in policy.allowed_tables:
            raise UnsafeQuery(f"table '{name}' is not allowed; allowed tables: {', '.join(sorted(policy.allowed_tables))}")
        alias_to_table[(table.alias or name).lower()] = name

    for func in tree.find_all(exp.Func):
        fname = (func.sql_name() if not isinstance(func, exp.Anonymous) else func.name).lower()
        if fname in BLOCKED_FUNCTIONS:
            raise UnsafeQuery(f"function {fname}() is not allowed")

    if policy.denied_columns:
        for col in tree.find_all(exp.Column):
            cname = col.name.lower()
            owner = alias_to_table.get(col.table.lower()) if col.table else None
            tables = [owner] if owner else list(alias_to_table.values())
            for t in tables:
                if cname in policy.denied_columns.get(t, set()):
                    raise UnsafeQuery(f"column '{cname}' on '{t}' is restricted")
        for star in tree.find_all(exp.Star):
            # COUNT(*) is fine; only a projected * (or t.*) would leak columns.
            if isinstance(star.parent, (exp.Count, exp.AggFunc)):
                continue
            if any(policy.denied_columns.get(t) for t in alias_to_table.values()):
                raise UnsafeQuery("SELECT * is not allowed on tables with restricted columns; list the columns")

    return _enforce_limit(tree, policy.max_rows).sql(dialect=dialect)


def _enforce_limit(tree: exp.Expression, max_rows: int) -> exp.Expression:
    limit = tree.args.get("limit")
    if limit is not None:
        try:
            current = int(limit.expression.this) if isinstance(limit, exp.Limit) else None
        except (AttributeError, TypeError, ValueError):
            current = None
        if current is not None and current <= max_rows:
            return tree
    if isinstance(tree, exp.Select):
        return tree.limit(max_rows, copy=True)
    # Set operations: wrap so the cap applies to the whole result.
    return exp.select("*").from_(tree.subquery("q")).limit(max_rows)
