"""Placed by dagslab during a check: export the results to CSV to compare them."""

import sys

import duckdb

OUT = "/work/data/.dagslab"
con = duckdb.connect("/work/data/billing.duckdb", read_only=True)
audit = ", loaded_as_of::date as loaded_as_of" if sys.argv[1] == "incremental" else ""
con.execute(f"""
    copy (
        select business_date::date as business_date, location_id, tickets::integer as tickets,
               revenue::decimal(12, 2) as revenue{audit}
        from location_daily_sales order by business_date, location_id
    ) to '{OUT}/{sys.argv[1]}_sales.csv' (header, delimiter ',')
""")
con.execute(f"""
    copy (
        select product_id, name, unit_price::decimal(10, 2) as unit_price,
               dbt_valid_from::date as valid_from, dbt_valid_to::date as valid_to
        from products_snapshot order by product_id, dbt_valid_from
    ) to '{OUT}/{sys.argv[1]}_products.csv' (header, delimiter ',')
""")
