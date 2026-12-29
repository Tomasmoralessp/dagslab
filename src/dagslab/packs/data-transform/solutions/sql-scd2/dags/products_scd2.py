"""Product history (SCD type 2) from daily snapshots, and sales at the price in force."""

import os
from datetime import datetime
from pathlib import Path

from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowSkipException
from airflow.timetables.interval import CronDataIntervalTimetable

SQL = Path(__file__).parent / "sql"
INPUT = Path("/opt/airflow/data/input/sql-scd2")
OUTPUT = Path("/opt/airflow/data/output/sql-scd2/sales")
DATABASE = Path("/opt/airflow/data/warehouse/scd2.duckdb")


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 11, 1), catchup=False, max_active_runs=1,
     default_args={"retries": 2}, tags=["dagslab"])
def products_scd2():
    @task
    def update_history(data_interval_start=None) -> str:
        """Store the snapshot of the day and rebuild the history from every stored snapshot:
        the order of the runs, and how many times each one runs, stop mattering."""
        import duckdb

        day = data_interval_start.strftime("%Y-%m-%d")
        source = INPUT / "products" / f"{day}.csv"
        if not source.exists():
            raise AirflowSkipException(f"no product snapshot for {day}")
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        with duckdb.connect(str(DATABASE)) as con:
            con.execute((SQL / "scd2_schema.sql").read_text())
            con.begin()
            con.execute("delete from product_snapshots where snapshot_date = $day", {"day": day})
            con.execute((SQL / "scd2_snapshot.sql").read_text(),
                        {"day": day, "source": str(source)})
            con.execute((SQL / "scd2_history.sql").read_text())
            con.commit()
        return day

    @task
    def price_sales(day: str) -> str:
        import duckdb

        target = OUTPUT / f"{day}.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp")
        with duckdb.connect(str(DATABASE), read_only=True) as con:
            query = (SQL / "scd2_sales.sql").read_text()
            con.execute(f"copy ({query}) to '{tmp}' (format csv, header)",
                        {"lines": str(INPUT / "ticket_lines" / f"{day}.csv")})
        os.replace(tmp, target)
        return str(target)

    price_sales(update_history())


products_scd2()
