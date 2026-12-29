"""Daily billing: load the delivery, build and test the star with dbt, then publish it."""

from datetime import datetime, timedelta
from pathlib import Path

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowFailException, AirflowSkipException
from airflow.timetables.interval import CronDataIntervalTimetable

LANDING = Path("/opt/airflow/data/landing")


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 12, 1), catchup=False, max_active_runs=1,
     default_args={"retries": 1, "retry_delay": timedelta(seconds=10)},
     tags=["dagslab", "billing"], template_searchpath="/opt/airflow/dags/sql")
def billing_warehouse():
    create_tables = SQLExecuteQueryOperator(task_id="create_tables", conn_id="warehouse",
                                            sql="schema.sql")

    @task
    def load_delivery(data_interval_start=None) -> None:
        """Replace what was delivered that day, in one transaction."""
        from airflow.providers.postgres.hooks.postgres import PostgresHook
        from billing.files import REQUIRED, BrokenContract, read_delivery

        day = data_interval_start.strftime("%Y-%m-%d")
        if not (LANDING / day).is_dir():
            raise AirflowSkipException(f"nothing was delivered on {day}")
        try:
            tables = read_delivery(LANDING / day)
        except BrokenContract as e:
            raise AirflowFailException(str(e)) from e
        with PostgresHook("warehouse").get_conn() as conn, conn.cursor() as cur:
            for name, rows in tables.items():
                columns = ["delivered_on", *REQUIRED[name]]
                cur.execute(f"delete from raw.{name} where delivered_on = %s", (day,))
                cur.executemany(
                    f"insert into raw.{name} ({', '.join(columns)}) "
                    f"values ({', '.join(['%s'] * len(columns))})",
                    [(day, *row) for row in rows])

    dbt_build = BashOperator(task_id="dbt_build", cwd="/opt/airflow/dbt", append_env=True,
                             bash_command="/opt/airflow/dbt_venv/bin/dbt build")
    publish = SQLExecuteQueryOperator(task_id="publish", conn_id="warehouse",
                                      sql="publish.sql", autocommit=False)

    create_tables >> load_delivery() >> dbt_build >> publish


billing_warehouse()
