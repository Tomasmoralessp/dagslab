"""Placed by dagslab during a check: export product_history to CSV to compare it."""

import duckdb

con = duckdb.connect("/opt/airflow/data/warehouse/scd2.duckdb", read_only=True)
con.execute("""
    copy (
        select product_id, name, category, unit_price::decimal(10, 2) as unit_price,
               vat_rate::decimal(4, 2) as vat_rate, valid_from::date as valid_from,
               valid_to::date as valid_to, is_current
        from product_history order by product_id, valid_from
    ) to '/opt/airflow/data/.dagslab/product_history.csv' (header, delimiter ',')
""")
