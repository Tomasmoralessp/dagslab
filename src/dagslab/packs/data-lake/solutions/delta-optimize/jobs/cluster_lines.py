"""Copy the lines into a table with liquid clustering."""

import sys

from pyspark.sql import SparkSession

SOURCE = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-optimize/lines"
TARGET = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-optimize/lines_clustered"

spark = SparkSession.builder.getOrCreate()
spark.sql(f"""
    create or replace table delta.`{TARGET}`
    using delta
    cluster by (business_date, product_id)
    as select * from delta.`{SOURCE}`
""")
spark.sql(f"optimize delta.`{TARGET}`")  # clusters what has been written so far
