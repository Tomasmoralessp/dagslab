"""Restaurant billing as a star schema in DuckDB, one business day per run."""

from datetime import datetime
from pathlib import Path

from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowSkipException
from airflow.timetables.interval import CronDataIntervalTimetable

SQL = Path(__file__).parent / "sql" / "star"
INPUT = Path("/opt/airflow/data/input/kimball-star")
DATABASE = Path("/opt/airflow/data/warehouse/star.duckdb")


def run_sql(day: str, *names: str) -> None:
    """Run SQL files in one transaction. They read the files of the day as {folder}."""
    import duckdb

    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(DATABASE)) as con:
        con.begin()
        for name in names:
            query = (SQL / name).read_text()
            con.execute(query.replace("{folder}", str(INPUT / day)).replace("{day}", day))
        con.commit()


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 11, 1), catchup=False, max_active_runs=1,
     default_args={"retries": 2}, tags=["dagslab"])
def billing_star():
    @task
    def create_schema(data_interval_start=None) -> str:
        day = data_interval_start.strftime("%Y-%m-%d")
        if not (INPUT / day).is_dir():
            raise AirflowSkipException(f"no files for {day}")
        run_sql(day, "schema.sql")
        return day

    @task
    def load_dimensions(day: str) -> str:
        run_sql(day, "dimensions.sql")
        return day

    @task
    def load_facts(day: str) -> str:
        run_sql(day, "fact_ticket_lines.sql", "fact_payments.sql")
        return day

    load_facts(load_dimensions(create_schema()))


billing_star()
