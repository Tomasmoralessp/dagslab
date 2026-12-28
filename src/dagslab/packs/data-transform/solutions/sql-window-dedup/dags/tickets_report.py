"""Clean the day's re-exported tickets and report sales per location with window functions."""

import os
from datetime import datetime
from pathlib import Path

from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowSkipException
from airflow.timetables.interval import CronDataIntervalTimetable

SQL = Path(__file__).parent / "sql"
INPUT = Path("/opt/airflow/data/input/sql-window-dedup/tickets")
OUTPUT = Path("/opt/airflow/data/output/sql-window-dedup")


def write_query(query: str, params: dict, target: Path, options: str) -> None:
    """COPY a query to a temporary file and rename it: nobody ever reads half a file."""
    import duckdb

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.tmp")
    with duckdb.connect() as con:
        con.execute(f"copy ({query}) to '{tmp}' ({options})", params)
    os.replace(tmp, target)


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 10, 1), catchup=False, default_args={"retries": 2},
     tags=["dagslab"])
def tickets_report():
    @task
    def clean_tickets(data_interval_start=None) -> str:
        day = data_interval_start.strftime("%Y-%m-%d")
        source = INPUT / f"{day}.csv"
        if not source.exists():
            raise AirflowSkipException(f"no export for {day}")
        target = OUTPUT / "tickets" / f"business_date={day}" / "tickets.parquet"
        write_query((SQL / "clean_tickets.sql").read_text(), {"source": str(source)}, target,
                    "format parquet")
        return day

    @task
    def build_report(day: str) -> str:
        target = OUTPUT / "report" / f"{day}.csv"
        write_query((SQL / "tickets_report.sql").read_text(),
                    {"tickets": f"{OUTPUT}/tickets/*/*.parquet", "day": day}, target,
                    "format csv, header")
        return str(target)

    build_report(clean_tickets())


tickets_report()
