"""Placed by dagslab during a check: deliver files, run the DAG and look at what is published.

    play.py dump FROM TO
    play.py CASE:DAY:STATE ...   e.g. renamed:2026-11-20:failed extra:2026-11-20:success

A CASE is a folder in .dagslab/cases with the files of one day. If the run has to fail, what was
published before must stay as it was. At the end, the days played are exported.
"""

import csv
import re
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from airflow.providers.postgres.hooks.postgres import PostgresHook

HERE = Path("/opt/airflow/data/.dagslab")
INPUT = Path("/opt/airflow/data/input/data-contracts")
PUBLISHED = "business_date, location_id, tickets, units, revenue"
QUARANTINE = "line_id, ticket_id, business_date, product_id, quantity, line_total, reason"


def query(sql, params=()):
    with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def published():
    return query(f"select {PUBLISHED} from published.daily_sales order by 1, 2")


def dump(start, end):
    for name, columns, table in (("daily_sales", PUBLISHED, "published.daily_sales"),
                                 ("quarantine", QUARANTINE, "quarantine.ticket_lines")):
        rows = query(f"select {columns} from {table} where business_date between %s and %s "
                     "order by 1, 2", (start, end))
        with open(HERE / f"{name}.csv", "w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(columns.split(", "))
            w.writerows(rows)


def play(step):
    case, day, want = step.split(":")
    folder = INPUT / day
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(HERE / "cases" / case, folder)
    before = published()
    run_date = date.fromisoformat(day) + timedelta(days=1)
    p = subprocess.run(["airflow", "dags", "test", "billing_publish", run_date.isoformat()],
                       capture_output=True, text=True)
    state = "success" if p.returncode == 0 else "failed"
    if state != want:
        errors = re.findall(r"^(?!.*\[warning).*(?:Error|Exception|FAIL).*", p.stdout + p.stderr, re.M)
        sys.exit(f"caso «{case}»: el run acaba en {state} y se esperaba {want}\n"
                 + "\n".join(errors[-8:] if state == "failed" else []))
    if want == "failed" and published() != before:
        sys.exit(f"caso «{case}»: el run falla, pero published.daily_sales ha cambiado. "
                 "Publica solo cuando todo lo anterior haya acabado bien")
    others = [[r for r in rows if r[0].isoformat() != day] for rows in (before, published())]
    if others[0] != others[1]:
        sys.exit(f"caso «{case}»: al publicar {day} han cambiado las filas de otros días. "
                 "¿Se quedó cargado un día que habías rechazado?")
    return day


args = sys.argv[1:]
if args[0] == "dump":
    dump(*args[1:])
else:
    days = [a.split(":")[1] for a in args]
    try:
        for a in args:
            play(a)
        dump(min(days), max(days))
    finally:
        for d in days:
            shutil.rmtree(INPUT / d, ignore_errors=True)
