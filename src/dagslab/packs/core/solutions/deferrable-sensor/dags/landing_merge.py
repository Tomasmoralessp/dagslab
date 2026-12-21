"""Wait (deferred) for a complete landing folder, then merge its parts."""
import csv
import glob
import os
from datetime import datetime

from airflow.sdk import dag, task

from shop.sensors import FileReadySensor

LANDING = "/opt/airflow/data/landing"
OUTPUT = "/opt/airflow/data/output/landing"


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab"])
def landing_merge():
    wait = FileReadySensor(task_id="wait_for_landing", path=LANDING + "/{{ ds }}/_SUCCESS",
                           poke_interval=2, timeout=600)

    @task
    def merge(ds=None) -> str:
        rows, header = [], None
        for part in sorted(glob.glob(f"{LANDING}/{ds}/part-*.csv")):
            with open(part, newline="") as f:
                reader = csv.reader(f)
                header = next(reader)
                rows.extend(reader)
        rows.sort(key=lambda r: r[0])
        os.makedirs(OUTPUT, exist_ok=True)
        out = f"{OUTPUT}/{ds}.csv"
        with open(out + ".tmp", "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header)
            w.writerows(rows)
        os.replace(out + ".tmp", out)
        return out

    wait >> merge()


landing_merge()
