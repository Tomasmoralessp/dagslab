"""Three writes on the same Delta table: overwrite, append, overwrite."""

import sys

from pyspark.sql import SparkSession

RAW = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-kata/raw"
TABLE = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-kata/tickets"
SCHEMA = ("ticket_id string, location_id string, business_date date, status string, "
          "total decimal(10,2), updated_at timestamp")

spark = SparkSession.builder.getOrCreate()

for name, mode in (("2026-12-01", "overwrite"), ("2026-12-02", "append"), ("snapshot", "overwrite")):
    df = spark.read.option("header", True).schema(SCHEMA).csv(f"{RAW}/{name}.csv")
    df.write.format("delta").mode(mode).save(TABLE)

spark.sql(f"describe history delta.`{TABLE}`").select(
    "version", "operation", "operationParameters", "operationMetrics").show(truncate=False)
