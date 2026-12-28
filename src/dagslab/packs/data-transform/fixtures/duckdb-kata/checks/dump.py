"""Placed by dagslab during a check: export the Parquet dataset to CSV to compare it."""

import duckdb

duckdb.execute("""
    copy (
        select business_date::date as business_date, location_id, location_name,
               tickets::int as tickets, revenue::decimal(12, 2) as revenue
        from read_parquet('/work/data/output/daily_sales/*/*.parquet', hive_partitioning = true)
        order by business_date, location_id
    ) to '/work/data/output/check_daily_sales.csv' (header, delimiter ',')
""")
