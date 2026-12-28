"""Daily billing lakehouse: bronze -> silver -> quality gate -> gold, all on Spark."""

from datetime import datetime, timedelta

from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowFailException
from airflow.timetables.interval import CronDataIntervalTimetable

MAX_REJECTED = 0.20


def spark_session():
    from pyspark.sql import SparkSession

    return SparkSession.builder.getOrCreate()  # SPARK_REMOTE says where


@dag(
    schedule=CronDataIntervalTimetable("@daily", timezone="UTC"),
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,  # every run merges into the same tables
    default_args={"retries": 2, "retry_delay": timedelta(seconds=30)},
    params={"landing": "/data/billing/landing", "lake": "/data/billing/lake"},
    tags=["dagslab", "lakehouse"],
)
def billing_lakehouse():
    @task
    def bronze(params=None, data_interval_start=None) -> str:
        from medallion import load_bronze

        day = data_interval_start.strftime("%Y-%m-%d")
        load_bronze(spark_session(), params["landing"], params["lake"], day)
        return day

    @task
    def silver(day: str, params=None) -> str:
        from medallion import build_silver

        build_silver(spark_session(), params["lake"], day)
        return day

    @task
    def quality_gate(day: str, params=None) -> str:
        rejected, total = spark_session().sql(f"""
            select count(q.ticket_id), count(*)
            from (select distinct ticket_id from delta.`{params['lake']}/bronze/tickets`
                  where _delivered_on = date'{day}') t
            left join delta.`{params['lake']}/silver/quarantine` q on q.ticket_id = t.ticket_id
        """).collect()[0]
        print(f"{day}: {rejected} of {total} tickets rejected")
        if total == 0 or rejected / total > MAX_REJECTED:
            # the data will be just as bad in a retry
            raise AirflowFailException(f"{rejected} of {total} tickets of {day} are in quarantine")
        return day

    @task
    def gold(day: str, params=None) -> None:
        from medallion import build_gold

        build_gold(spark_session(), params["lake"], day)

    gold(quality_gate(silver(bronze())))


billing_lakehouse()
