"""Producer and consumer linked by an asset: the report runs when the staging file changes."""
from datetime import datetime

from airflow.sdk import Asset, dag, task

STAGING = "/opt/airflow/data/staging/orders.parquet"
orders_parquet = Asset(f"file://{STAGING}")


@dag(schedule=None, start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab"])
def orders_stage():
    @task(outlets=[orders_parquet])
    def stage() -> str:
        import os

        import duckdb

        os.makedirs(os.path.dirname(STAGING), exist_ok=True)
        tmp = STAGING + ".tmp"
        duckdb.sql(f"""
            copy (select * from read_csv('/opt/airflow/data/input/orders.csv',
                                         types={{'amount': 'DECIMAL(10,2)'}}))
            to '{tmp}' (format parquet)""")
        os.replace(tmp, STAGING)
        return STAGING

    stage()


@dag(schedule=[orders_parquet], start_date=datetime(2026, 1, 1), catchup=False, tags=["dagslab"])
def orders_report():
    @task
    def report() -> str:
        import os

        import duckdb

        out = "/opt/airflow/data/output/report/customer_totals.csv"
        os.makedirs(os.path.dirname(out), exist_ok=True)
        rows = duckdb.sql(f"""
            select customer, count(*) as orders, sum(amount) as total
            from read_parquet('{STAGING}')
            where status = 'paid'
            group by customer
            order by total desc, customer""").fetchall()
        with open(out + ".tmp", "w") as f:
            f.write("customer,orders,total\n")
            for c, n, t in rows:
                f.write(f"{c},{n},{t:.2f}\n")
        os.replace(out + ".tmp", out)
        return out

    report()


orders_stage()
orders_report()
