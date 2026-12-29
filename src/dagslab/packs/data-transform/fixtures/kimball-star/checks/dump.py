"""Placed by dagslab during a check: export the star to CSV, through its own keys."""

import duckdb

OUT = "/opt/airflow/data/.dagslab"
con = duckdb.connect("/opt/airflow/data/warehouse/star.duckdb", read_only=True)
QUERIES = {
    "ticket_lines": """
        select f.line_id, d.date::date as business_date, l.location_id, s.shift_id, p.product_id,
               p.unit_price::decimal(10, 2) as catalog_price, f.status,
               f.quantity::integer as quantity, f.line_total::decimal(12, 2) as line_total
        from fact_ticket_lines f
        join dim_date d using (date_key)
        join dim_location l using (location_key)
        join dim_shift s using (shift_key)
        join dim_product p using (product_key)
        order by f.line_id""",
    "payments": """
        select f.payment_id, f.ticket_id, d.date::date as business_date, l.location_id, f.method,
               f.amount::decimal(12, 2) as amount
        from fact_payments f
        join dim_date d using (date_key)
        join dim_location l using (location_key)
        order by f.payment_id""",
    "products": """
        select product_id, name, category, unit_price::decimal(10, 2) as unit_price,
               valid_from::date as valid_from, valid_to::date as valid_to, is_current
        from dim_product where product_id <> 'unknown' order by product_id, valid_from""",
    "dates": """
        select date_key::integer as date_key, date::date as date, year::integer as year,
               month::integer as month, day::integer as day,
               iso_weekday::integer as iso_weekday, is_weekend
        from dim_date where date in (select d.date from fact_ticket_lines join dim_date d using (date_key))
        order by date_key""",
    "reconciliation": """
        select business_date::date as business_date, location_id, sales::decimal(12, 2) as sales,
               payments::decimal(12, 2) as payments, difference::decimal(12, 2) as difference
        from daily_reconciliation order by business_date, location_id""",
}
for name, query in QUERIES.items():
    con.execute(f"copy ({query}) to '{OUT}/{name}.csv' (header, delimiter ',')")
