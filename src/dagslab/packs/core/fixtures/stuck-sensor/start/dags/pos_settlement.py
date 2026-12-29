"""Settle each business day once the POS export of that day has landed.

The run starts at 23:30, when the last restaurant closes. The POS uploads the folder
landing/<business date>/ during the night and writes _SUCCESS at the very end.
"""

import csv
import os
from datetime import datetime
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.standard.sensors.filesystem import FileSensor
from airflow.sdk import dag, task

LANDING = Path("/opt/airflow/data/landing")
COLUMNS = ["ticket_id", "location_id", "status", "total", "updated_at"]


@dag(
    schedule="30 23 * * *",
    start_date=datetime(2026, 12, 1),
    end_date=datetime(2026, 12, 10),  # the lab only has exports for the first days of December
    catchup=False,
    template_searchpath="/opt/airflow/dags/sql",
    tags=["billing"],
)
def pos_settlement():
    wait_for_export = FileSensor(
        task_id="wait_for_export",
        fs_conn_id="landing",
        filepath="{{ ds }}/_SUCCESS",
        deferrable=True,  # the wait takes hours: do not hold a worker slot
        poke_interval=5,
        timeout=int(os.environ["EXPORT_TIMEOUT_SECONDS"]),
    )

    @task
    def load_tickets(ds=None) -> int:
        """The export of a day replaces that day in staging, in one transaction."""
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        with open(LANDING / ds / "tickets.csv", newline="") as f:
            rows = [(*(r[c] for c in COLUMNS), ds) for r in csv.DictReader(f)]
        hook = PostgresHook(postgres_conn_id="warehouse")
        with hook.get_conn() as conn, conn.cursor() as cur:
            cur.execute("delete from staging.tickets where business_date = %s", (ds,))
            cur.executemany(
                "insert into staging.tickets "
                "(ticket_id, location_id, status, total, updated_at, business_date) "
                "values (%s, %s, %s, %s, %s, %s)", rows)
        return len(rows)

    settle_day = SQLExecuteQueryOperator(
        task_id="settle_day",
        conn_id="warehouse",
        sql="daily_settlement.sql",
    )

    wait_for_export >> load_tickets() >> settle_day


pos_settlement()
