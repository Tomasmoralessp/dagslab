"""Load the payments of each business day and refresh mart.daily_payments."""

import csv
from datetime import datetime, timedelta
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task

LANDING = Path("/opt/airflow/data/landing/payments")
COLUMNS = ["payment_id", "ticket_id", "method", "amount", "paid_at"]


@dag(
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    end_date=datetime(2026, 12, 10),  # the lab only has exports for the first days of December
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(seconds=5)},
    template_searchpath="/opt/airflow/dags/sql",
    tags=["billing"],
)
def payments_daily():
    @task
    def load_payments(ds=None) -> int:
        """The file of a day replaces that day in staging, in one transaction."""
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        with open(LANDING / f"{ds}.csv", newline="") as f:
            rows = [(*(r[c] for c in COLUMNS), ds) for r in csv.DictReader(f)]
        hook = PostgresHook(postgres_conn_id="warehouse")
        with hook.get_conn() as conn, conn.cursor() as cur:
            cur.execute("delete from staging.payments where business_date = %s", (ds,))
            cur.executemany(
                "insert into staging.payments "
                "(payment_id, ticket_id, method, amount, paid_at, business_date) "
                "values (%s, %s, %s, %s, %s, %s)", rows)
        return len(rows)

    refresh_mart = SQLExecuteQueryOperator(
        task_id="refresh_mart",
        conn_id="billing_dwh",
        sql="daily_payments.sql",
    )

    load_payments() >> refresh_mart


payments_daily()
