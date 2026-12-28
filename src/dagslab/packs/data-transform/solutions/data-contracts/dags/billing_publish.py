"""Billing with a gate: write, audit and only then publish.

check_files >> split_lines >> load_raw >> dbt_build >> publish
"""

import csv
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowFailException, AirflowSkipException
from airflow.timetables.interval import CronDataIntervalTimetable

INPUT = Path("/opt/airflow/data/input/data-contracts")
CONTRACT = Path(__file__).parent / "contracts" / "billing.yaml"
LINE_COLUMNS = ["line_id", "ticket_id", "business_date", "product_id", "quantity", "line_total"]
TICKET_COLUMNS = ["ticket_id", "location_id", "business_date", "status", "total"]


def read_rows(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def replace_day(cur, table: str, columns: list[str], day: str, rows: list[dict]) -> None:
    cur.execute(f"delete from {table} where business_date = %s", (day,))
    if rows:
        cur.executemany(f"insert into {table} ({', '.join(columns)}) "
                        f"values ({', '.join(['%s'] * len(columns))})",
                        [[r[c] for c in columns] for r in rows])


def rejected_because(line: dict, products: set[str]) -> str | None:
    if Decimal(line["line_total"]) < 0 or int(line["quantity"]) <= 0:
        return "negative_amount"
    if line["product_id"] not in products:
        return "unknown_product"
    return None


def split(day: str) -> tuple[list[dict], list[dict]]:
    """Lines of the day that can be loaded, and lines for the quarantine with their reason."""
    products = {p["product_id"] for p in read_rows(INPUT / "products.csv")}
    good, bad = [], []
    for line in read_rows(INPUT / day / "ticket_lines.csv"):
        row = {**line, "business_date": day}
        reason = rejected_because(line, products)
        if reason:
            bad.append({**row, "reason": reason})
        else:
            good.append(row)
    return good, bad


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 11, 1), catchup=False, max_active_runs=1, tags=["dagslab"],
     default_args={"retries": 1, "retry_delay": timedelta(seconds=10)},
     template_searchpath="/opt/airflow/dags/sql")
def billing_publish():
    create_tables = SQLExecuteQueryOperator(task_id="create_tables", conn_id="warehouse",
                                            sql="publish_schema.sql")

    @task
    def check_files(data_interval_start=None) -> str:
        """Structure first: a file without a promised column stops everything, untouched."""
        import yaml

        day = data_interval_start.strftime("%Y-%m-%d")
        if not (INPUT / day).is_dir():
            raise AirflowSkipException(f"no files for {day}")
        required = yaml.safe_load(CONTRACT.read_text())["required_columns"]
        for name, columns in required.items():
            with open(INPUT / day / f"{name}.csv", newline="") as f:
                header = next(csv.reader(f), [])
            missing = [c for c in columns if c not in header]
            if missing:  # retrying does not fix a file
                raise AirflowFailException(f"{name}.csv breaks the contract: no {missing}")
        return day

    @task
    def quarantine(day: str) -> str:
        """Set the bad lines aside. Too many of them mean a broken export, not bad lines."""
        import yaml
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        good, bad = split(day)
        with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
            replace_day(cur, "quarantine.ticket_lines", [*LINE_COLUMNS, "reason"], day, bad)
        limit = yaml.safe_load(CONTRACT.read_text())["max_quarantined"]
        if len(bad) > limit * (len(good) + len(bad)):
            raise AirflowFailException(f"{len(bad)} of {len(good) + len(bad)} lines are bad")
        return day

    @task
    def load_raw(day: str) -> None:
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        good, _ = split(day)
        with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
            replace_day(cur, "billing_raw.tickets", TICKET_COLUMNS, day,
                        read_rows(INPUT / day / "tickets.csv"))
            replace_day(cur, "billing_raw.ticket_lines", LINE_COLUMNS, day, good)

    # one command is enough here: nobody needs to retry a single model of three
    dbt_build = BashOperator(
        task_id="dbt_build", cwd="/opt/airflow/dbt/publish",
        bash_command="/opt/airflow/dbt_venv/bin/dbt build", append_env=True,
    )
    publish = SQLExecuteQueryOperator(task_id="publish", conn_id="warehouse",
                                      sql="publish.sql", autocommit=False)

    files = check_files()
    create_tables >> files
    load_raw(quarantine(files)) >> dbt_build >> publish


billing_publish()
