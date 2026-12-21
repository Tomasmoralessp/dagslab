"""Daily shipments report: short-circuit, dynamic mapping, multiple outputs and branching."""
import csv
import os
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from airflow.sdk import dag, task

DATA = Path("/opt/airflow/data")
INPUT = DATA / "input" / "shipments.csv"
OUTPUT = DATA / "output" / "shipments"
FIELDS = ["shipment_id", "region", "weight_kg", "status", "shipped_on"]


def _write(path: Path, header: list[str], rows: list[list]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)
    return str(path)


def _delivered() -> list[dict]:
    with open(INPUT, newline="") as f:
        return [r for r in csv.DictReader(f) if r["status"] == "delivered"]


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab"])
def shipments_report():
    @task
    def extract(ds=None) -> list[dict]:
        return [r for r in _delivered() if r["shipped_on"] == ds]

    @task.short_circuit
    def has_shipments(rows: list[dict]) -> bool:
        return bool(rows)

    @task
    def regions(rows: list[dict]) -> list[str]:
        return sorted({r["region"] for r in rows})

    @task
    def write_region(region: str, rows: list[dict], ds=None) -> str:
        mine = sorted((r for r in rows if r["region"] == region), key=lambda r: r["shipment_id"])
        return _write(OUTPUT / ds / f"{region}.csv", ["shipment_id", "weight_kg"],
                      [[r["shipment_id"], r["weight_kg"]] for r in mine])

    @task(multiple_outputs=True)
    def stats(rows: list[dict]) -> dict:
        total = sum(Decimal(r["weight_kg"]) for r in rows)
        return {"shipments": len(rows), "total_kg": f"{total:.2f}"}

    @task
    def write_summary(shipments: int, total_kg: str, ds=None) -> str:
        return _write(OUTPUT / ds / "summary.csv", ["shipments", "total_kg"], [[shipments, total_kg]])

    @task.branch
    def is_monday(ds=None) -> str:
        return "weekly_rollup" if date.fromisoformat(ds).weekday() == 0 else "skip_rollup"

    @task
    def weekly_rollup(ds=None) -> str:
        end = date.fromisoformat(ds)
        start = end - timedelta(days=6)
        agg: dict[str, list] = defaultdict(lambda: [0, Decimal(0)])
        for r in _delivered():
            if start <= date.fromisoformat(r["shipped_on"]) <= end:
                agg[r["region"]][0] += 1
                agg[r["region"]][1] += Decimal(r["weight_kg"])
        return _write(OUTPUT / ds / "weekly.csv", ["region", "shipments", "total_kg"],
                      [[k, n, f"{t:.2f}"] for k, (n, t) in sorted(agg.items())])

    @task
    def skip_rollup() -> None:
        return None

    @task(trigger_rule="none_failed_min_one_success")
    def done() -> None:
        return None

    rows = extract()
    gate = has_shipments(rows)
    regs = regions(rows)
    s = stats(rows)
    branch = is_monday()
    gate >> [regs, s, branch]
    write_region.partial(rows=rows).expand(region=regs)
    write_summary(s["shipments"], s["total_kg"])
    branch >> [weekly_rollup(), skip_rollup()] >> done()


shipments_report()
