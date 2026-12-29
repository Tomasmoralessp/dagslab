"""Placed by dagslab during a check.

    marts.py dump FROM TO     export both marts to CSV, only those days
    marts.py forget FROM TO   delete those days from raw
"""

import csv
import sys

from airflow.providers.postgres.hooks.postgres import PostgresHook

action, start, end = sys.argv[1:]
OUT = "/opt/airflow/data/.dagslab"
MARTS = {"location_sales": "business_date, location_id, tickets, revenue",
         "product_sales": "business_date, product_id, quantity, revenue"}

with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
    if action == "forget":
        for table in ("tickets", "ticket_lines"):
            cur.execute(f"delete from raw.{table} where business_date between %s and %s",
                        (start, end))
    else:
        for mart, columns in MARTS.items():
            cur.execute(f"select {columns} from analytics.{mart} "
                        "where business_date between %s and %s order by 1, 2", (start, end))
            with open(f"{OUT}/{mart}.csv", "w", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(columns.split(", "))
                w.writerows(cur)
