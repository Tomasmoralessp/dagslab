"""Reference solution: first-taskflow."""

import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from airflow.sdk import dag, task

DATA = Path("/opt/airflow/data")


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab", "ramp"])
def first_taskflow():
    @task
    def extract() -> list[dict]:
        with open(DATA / "input" / "orders.csv", newline="") as f:
            return list(csv.DictReader(f))

    @task
    def transform(orders: list[dict]) -> list[dict]:
        totals: dict[str, list] = defaultdict(lambda: [0, 0.0])
        for o in orders:
            if o["status"] == "paid":
                totals[o["customer"]][0] += 1
                totals[o["customer"]][1] += float(o["amount"])
        rows = [{"customer": c, "orders": n, "total": f"{t:.2f}"} for c, (n, t) in totals.items()]
        rows.sort(key=lambda r: (-float(r["total"]), r["customer"]))
        return rows

    @task
    def load(rows: list[dict]) -> str:
        out = DATA / "output" / "customer_totals.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["customer", "orders", "total"], lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return str(out)

    load(transform(extract()))


first_taskflow()
