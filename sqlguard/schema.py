"""Describe the database to the LLM: tables, columns, types and a few sample values."""
from __future__ import annotations

import duckdb


def describe(con: duckdb.DuckDBPyConnection, tables: list[str], samples: int = 3,
             hidden: dict[str, set[str]] | None = None) -> str:
    hidden = hidden or {}
    lines = []
    for t in sorted(tables):
        cols = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = ? ORDER BY ordinal_position", [t]).fetchall()
        visible = [(c, ty) for c, ty in cols if c.lower() not in hidden.get(t.lower(), set())]
        lines.append(f"TABLE {t}(")
        for c, ty in visible:
            vals = con.execute(f'SELECT DISTINCT "{c}" FROM "{t}" WHERE "{c}" IS NOT NULL LIMIT {samples}').fetchall()
            example = ", ".join(repr(v[0]) for v in vals)
            lines.append(f"  {c} {ty}  -- e.g. {example}")
        lines.append(")")
    return "\n".join(lines)
