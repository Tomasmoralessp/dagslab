"""Daily export of the shop orders updated in each data interval."""
from datetime import datetime

from airflow.sdk import dag
from airflow.timetables.interval import CronDataIntervalTimetable

from shop.operators import ShopOrdersToCsvOperator


@dag(schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
     start_date=datetime(2026, 12, 1), catchup=False, tags=["dagslab"],
     default_args={"retries": 2})
def shop_orders():
    ShopOrdersToCsvOperator(
        task_id="export_orders",
        since="{{ data_interval_start.isoformat() }}",
        before="{{ data_interval_end.isoformat() }}",
        output_path="/opt/airflow/data/output/shop/{{ data_interval_start | ds }}.csv",
    )


shop_orders()
