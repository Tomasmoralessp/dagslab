"""Load the tickets of each business day and refresh that day in mart.daily_revenue."""

import csv
from datetime import datetime
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task

LANDING = Path("/opt/airflow/data/landing/tickets")
COLUMNS = ["ticket_id", "location_id", "status", "total", "updated_at"]


@dag(
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    end_date=datetime(2026, 12, 10),  # the lab only has exports for the first days of December
    catchup=False,
    max_active_runs=1,
    template_searchpath="/opt/airflow/dags/sql",
    tags=["billing"],
)
def daily_revenue():
    @task
    def load_tickets(ds=None) -> int:
        """The file of a day replaces the POS tickets of that day, in one transaction.

        Tickets typed in by hand are in no file: they stay.
        """
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        with open(LANDING / f"{ds}.csv", newline="") as f:
            rows = [(*(r[c] for c in COLUMNS), ds) for r in csv.DictReader(f)]
        hook = PostgresHook(postgres_conn_id="warehouse")
        with hook.get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                "delete from staging.tickets where business_date = %s and source = 'pos'", (ds,))
            cur.executemany(
                "insert into staging.tickets "
                "(ticket_id, location_id, status, total, updated_at, business_date) "
                "values (%s, %s, %s, %s, %s, %s)", rows)
        return len(rows)

    refresh_mart = SQLExecuteQueryOperator(
        task_id="refresh_mart",
        conn_id="warehouse",
        sql="daily_revenue.sql",
    )

    load_tickets() >> refresh_mart


daily_revenue()
