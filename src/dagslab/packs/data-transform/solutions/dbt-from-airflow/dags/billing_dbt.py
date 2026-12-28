"""Load one business day into Postgres and transform it with dbt, one task per model."""

import csv
from datetime import datetime, timedelta
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowSkipException
from airflow.timetables.interval import CronDataIntervalTimetable
from cosmos import (
    DbtTaskGroup,
    ExecutionConfig,
    ProfileConfig,
    ProjectConfig,
    RenderConfig,
)
from cosmos.constants import InvocationMode

INPUT = Path("/opt/airflow/data/input/dbt-from-airflow")
DBT_PROJECT = Path("/opt/airflow/dbt")
DBT = "/opt/airflow/dbt_venv/bin/dbt"
DAILY = {
    "tickets": ["ticket_id", "location_id", "business_date", "status", "total"],
    "ticket_lines": ["line_id", "ticket_id", "business_date", "product_id", "quantity",
                     "line_total"],
}


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 11, 1), catchup=False, max_active_runs=1,
     tags=["dagslab"],
     # a test that fails will fail again: do not wait five minutes to find out
     default_args={"retries": 1, "retry_delay": timedelta(seconds=10)},
     template_searchpath="/opt/airflow/dags/sql")
def billing_dbt():
    create_raw = SQLExecuteQueryOperator(task_id="create_raw", conn_id="warehouse",
                                         sql="billing_raw.sql")

    @task
    def load_day(data_interval_start=None) -> str:
        """Replace the rows of the day in raw, both tables in one transaction."""
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        day = data_interval_start.strftime("%Y-%m-%d")
        folder = INPUT / day
        if not folder.is_dir():
            raise AirflowSkipException(f"no files for {day}")
        with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
            for table, columns in DAILY.items():
                with open(folder / f"{table}.csv", newline="") as f:
                    rows = [tuple(r[c] for c in columns) for r in csv.DictReader(f)]
                cur.execute(f"delete from raw.{table} where business_date = %s", (day,))
                cur.executemany(f"insert into raw.{table} ({', '.join(columns)}) "
                                f"values ({', '.join(['%s'] * len(columns))})", rows)
        return day

    dbt = DbtTaskGroup(
        group_id="dbt",
        project_config=ProjectConfig(DBT_PROJECT),
        profile_config=ProfileConfig(profile_name="billing", target_name="dev",
                                     profiles_yml_filepath=DBT_PROJECT / "profiles.yml"),
        execution_config=ExecutionConfig(dbt_executable_path=DBT,
                                         invocation_mode=InvocationMode.SUBPROCESS),
        # a relationships test needs both models: run it once both are built
        render_config=RenderConfig(dbt_executable_path=DBT,
                                   invocation_mode=InvocationMode.SUBPROCESS,
                                   should_detach_multiple_parents_tests=True),
    )

    create_raw >> load_day() >> dbt


billing_dbt()
