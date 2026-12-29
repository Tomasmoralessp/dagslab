"""Join the small files of the table and sort the data by product."""

import sys

from pyspark.sql import SparkSession

TABLE = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-optimize/lines"

spark = SparkSession.builder.getOrCreate()
before = spark.sql(f"describe detail delta.`{TABLE}`").collect()[0]["numFiles"]
spark.sql(f"optimize delta.`{TABLE}` zorder by (product_id)")
after = spark.sql(f"describe detail delta.`{TABLE}`").collect()[0]["numFiles"]
print(f"files: {before} -> {after}")
