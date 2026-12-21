"""Reference solution: daily-partitions."""

import csv
import os
from datetime import datetime
from pathlib import Path

from airflow.sdk import dag, task
from airflow.timetables.interval import CronDataIntervalTimetable

DATA = Path("/opt/airflow/data")


@dag(
    schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
    start_date=datetime(2026, 12, 1),
    catchup=False,
    default_args={"retries": 2},
    tags=["dagslab", "ramp"],
)
def daily_orders():
    @task
    def extract(data_interval_start=None, data_interval_end=None) -> list[dict]:
        rows = []
        with open(DATA / "input" / "daily_orders.csv", newline="") as f:
            for r in csv.DictReader(f):
                ts = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
                if r["status"] == "paid" and data_interval_start <= ts < data_interval_end:
                    rows.append({k: r[k] for k in ("order_id", "customer", "amount")})
        return sorted(rows, key=lambda r: r["order_id"])

    @task
    def write_partition(rows: list[dict], data_interval_start=None) -> str:
        day = data_interval_start.strftime("%Y-%m-%d")
        folder = DATA / "output" / "daily" / f"date={day}"
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / "orders.csv.tmp"
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["order_id", "customer", "amount"], lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        os.replace(tmp, folder / "orders.csv")  # atomic: readers never see half a file
        return str(folder)

    write_partition(extract())


daily_orders()
