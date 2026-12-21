from datetime import datetime

from airflow.sdk import dag, task


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab"])
def smoke():
    @task
    def hello() -> str:
        import duckdb

        return f"hello from duckdb {duckdb.__version__}"

    hello()


smoke()
