"""Run every sql/*.sql file, in name order, against data/kata.duckdb."""

from pathlib import Path

import duckdb

Path("data/output").mkdir(parents=True, exist_ok=True)
with duckdb.connect("data/kata.duckdb") as con:
    for path in sorted(Path("sql").glob("*.sql")):
        con.execute(path.read_text())
        print(f"{path}: ok")
