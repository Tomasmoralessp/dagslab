"""Load the orders snapshot into the warehouse and rebuild the customer mart."""
import csv
from datetime import datetime

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.sdk import dag, task

INPUT = "/opt/airflow/data/input/orders.csv"
FIELDS = ["order_id", "customer", "amount", "status", "created_at"]


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab"],
     template_searchpath="/opt/airflow/dags/sql")
def orders_to_pg():
    create_tables = SQLExecuteQueryOperator(task_id="create_tables", conn_id="warehouse",
                                            sql="schema.sql")

    @task
    def load_orders() -> int:
        """The file is a full snapshot: replace staging.orders in one transaction."""
        from airflow.providers.postgres.hooks.postgres import PostgresHook

        with open(INPUT, newline="") as f:
            rows = [tuple(r[c] for c in FIELDS) for r in csv.DictReader(f)]
        hook = PostgresHook(postgres_conn_id="warehouse")
        with hook.get_conn() as conn, conn.cursor() as cur:
            cur.execute("delete from staging.orders")
            cur.executemany(
                "insert into staging.orders (order_id, customer, amount, status, created_at) "
                "values (%s, %s, %s, %s, %s)", rows)
        return len(rows)

    build_mart = SQLExecuteQueryOperator(task_id="build_mart", conn_id="warehouse",
                                         sql="customer_totals.sql", autocommit=True)

    create_tables >> load_orders() >> build_mart


orders_to_pg()
