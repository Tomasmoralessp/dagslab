-- OVERWRITE empties the folder first: partitions of an earlier run do not survive.
copy (select * from daily_sales order by business_date, location_id)
to 'data/output/daily_sales'
(format parquet, partition_by (business_date), overwrite);
