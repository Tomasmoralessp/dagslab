"""Load the tickets of each business day and refresh mart.daily_sales."""

import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task

LANDING = Path("/opt/airflow/data/landing/tickets")


@dag(
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    end_date=datetime(2026, 12, 10),  # the lab only has exports for the first days of December
    catchup=False,
    max_active_runs=1,
    template_searchpath="/opt/airflow/dags/sql",
    tags=["billing"],
)
def daily_sales():
    @task
    def load_tickets(ds=None) -> int:
        """The file of a day replaces that day in staging, in one transaction."""
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        rows = []
        with open(LANDING / f"{ds}.csv", newline="") as f:
            for r in csv.DictReader(f):
                rows.append((
                    r["ticket_id"],
                    r["location_id"],
                    r["business_date"],
                    r["status"],
                    Decimal(r.get("total") or 0),
                    r["updated_at"],
                ))
        hook = PostgresHook(postgres_conn_id="warehouse")
        with hook.get_conn() as conn, conn.cursor() as cur:
            cur.execute("delete from staging.tickets where business_date = %s", (ds,))
            cur.executemany(
                "insert into staging.tickets "
                "(ticket_id, location_id, business_date, status, total, updated_at) "
                "values (%s, %s, %s, %s, %s, %s)", rows)
        return len(rows)

    refresh_mart = SQLExecuteQueryOperator(
        task_id="refresh_mart",
        conn_id="warehouse",
        sql="daily_sales.sql",
    )

    load_tickets() >> refresh_mart


daily_sales()
