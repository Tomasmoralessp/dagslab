"""Placed by dagslab during a check: deliver files, run the DAG and export the marts.

    play.py dump FROM TO
    play.py CASE:DAY:STATE ...    CASE is a folder of .dagslab/cases, or - to use what is there

If a run has to fail, the marts must stay as they were.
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
LANDING = Path("/opt/airflow/data/landing")
EXPORTS = {
    "daily_billing": ("business_date,location_id,tickets,sales,payments,difference", """
        select business_date::date, location_id, tickets::integer, sales::numeric(12, 2),
               payments::numeric(12, 2), difference::numeric(12, 2)
        from marts.daily_billing where business_date between %s and %s order by 1, 2"""),
    "fact_ticket_lines": ("line_id,business_date,location_id,product_id,product_name,"
                          "catalog_price,quantity,line_total", """
        select f.line_id, d.date::date, l.location_id, p.product_id, p.name,
               p.unit_price::numeric(10, 2), f.quantity::integer, f.line_total::numeric(12, 2)
        from marts.fact_ticket_lines f
        join marts.dim_date d using (date_key)
        join marts.dim_location l using (location_key)
        join marts.dim_product p using (product_key)
        where d.date between %s and %s order by 1"""),
}
DIMENSION = ("dim_product", "product_id,name,category,unit_price,valid_from,valid_to,is_current", """
    select product_id, name, category, unit_price::numeric(10, 2), valid_from::date,
           valid_to::date, lower(is_current::text)
    from marts.dim_product where product_id <> 'unknown' order by product_id, valid_from""")
QUARANTINE = ("quarantine", "line_id,ticket_id,quantity,line_total,reason", """
    select line_id, ticket_id, quantity::integer, line_total::numeric(12, 2), reason
    from quarantine.ticket_lines order by line_id""")


def query(sql, params=None):
    with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def write(name, header, rows):
    with open(HERE / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split(","))
        w.writerows(rows)


def dump(start, end):
    for name, (header, sql) in EXPORTS.items():
        write(name, header, query(sql, (start, end)))
    for name, header, sql in (DIMENSION, QUARANTINE):
        write(name, header, query(sql))


def everything():
    every_day = ("2000-01-01", "2100-01-01")
    return [query(sql, every_day) for _, sql in EXPORTS.values()] + [query(DIMENSION[2])]


def play(step):
    case, day, want = step.split(":")
    if case != "-":
        shutil.rmtree(LANDING / day, ignore_errors=True)
        shutil.copytree(HERE / "cases" / case, LANDING / day)
    before = everything()
    run_date = date.fromisoformat(day) + timedelta(days=1)
    p = subprocess.run(["airflow", "dags", "test", "billing_warehouse", run_date.isoformat()],
                       capture_output=True, text=True)
    state = "success" if p.returncode == 0 else "failed"
    if state != want:
        errors = re.findall(r"^(?!.*\[warning).*(?:Error|Exception|FAIL).*", p.stdout + p.stderr, re.M)
        sys.exit(f"entrega del {day} ({case}): el run acaba en {state} y se esperaba {want}\n"
                 + "\n".join(errors[-8:] if state == "failed" else []))
    if want == "failed" and everything() != before:
        sys.exit(f"entrega del {day} ({case}): el run falla, pero las tablas de marts han cambiado")


args = sys.argv[1:]
if args[0] == "dump":
    dump(*args[1:])
else:
    steps = [a.split(":") for a in args]
    try:
        for a in args:
            play(a)
        dump("2026-12-01", "2026-12-31")
    finally:
        for case, day, _ in steps:
            if case != "-":
                shutil.rmtree(LANDING / day, ignore_errors=True)
