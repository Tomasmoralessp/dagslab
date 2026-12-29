"""Lines sold -> one row per day and location."""

import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

OUT = sys.argv[2] if len(sys.argv) > 2 else "/data/spark-kata/out"

spark = SparkSession.builder.getOrCreate()
report = (spark.read.parquet(f"{OUT}/sales")
          .groupBy("business_date", "location_id")
          .agg(F.countDistinct("ticket_id").alias("tickets"),
               F.sum("quantity").alias("units"),
               F.sum("line_total").cast("decimal(12,2)").alias("revenue"),
               F.approx_count_distinct("product_id").alias("approx_products"))
          .withColumn("avg_ticket", (F.col("revenue") / F.col("tickets")).cast("decimal(10,2)")))

report.write.mode("overwrite").parquet(f"{OUT}/daily")
report.orderBy("business_date", "location_id").show()
