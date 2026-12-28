"""Load the tickets of each business day and refresh mart.daily_sales."""

import csv
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task

LANDING = Path("/opt/airflow/data/landing/tickets")

# The layouts we know, by their column with the amount. Anything else has to be looked at
# by a person before it is loaded.
COMMON = {"ticket_id", "location_id", "business_date", "status", "updated_at"}
LAYOUTS = {
    "total": COMMON | {"total"},
    "total_amount": COMMON | {"total_amount", "channel"},  # since 2026-12-05
}


def amount_column(header: list[str], name: str) -> str:
    """Which column has the amount; fails if the file has none of the known layouts."""
    for column, layout in LAYOUTS.items():
        if len(header) == len(layout) and set(header) == layout:
            return column
    raise ValueError(f"{name}: unknown layout {header}. "
                     f"Known ones: {[sorted(layout) for layout in LAYOUTS.values()]}")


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
            reader = csv.DictReader(f)
            amount = amount_column(list(reader.fieldnames or []), f.name)
            for r in reader:
                rows.append((
                    r["ticket_id"],
                    r["location_id"],
                    r["business_date"],
                    r["status"],
                    Decimal(r[amount]),  # no default: a missing amount is an error
                    r["updated_at"],
                    r.get("channel"),
                ))
        hook = PostgresHook(postgres_conn_id="warehouse")
        with hook.get_conn() as conn, conn.cursor() as cur:
            cur.execute("delete from staging.tickets where business_date = %s", (ds,))
            cur.executemany(
                "insert into staging.tickets "
                "(ticket_id, location_id, business_date, status, total, updated_at, channel) "
                "values (%s, %s, %s, %s, %s, %s, %s)", rows)
        return len(rows)

    refresh_mart = SQLExecuteQueryOperator(
        task_id="refresh_mart",
        conn_id="warehouse",
        sql="daily_sales.sql",
    )

    load_tickets() >> refresh_mart


daily_sales()
