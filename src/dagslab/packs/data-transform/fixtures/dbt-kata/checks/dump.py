"""Placed by dagslab during a check: export the mart to CSV to compare it."""

import duckdb

con = duckdb.connect("/work/data/billing.duckdb", read_only=True)
con.execute("""
    copy (
        select business_date::date as business_date, product_id, product_name, category,
               quantity::integer as quantity, revenue::decimal(12, 2) as revenue
        from product_sales order by business_date, product_id
    ) to '/work/data/.dagslab/product_sales.csv' (header, delimiter ',')
""")
