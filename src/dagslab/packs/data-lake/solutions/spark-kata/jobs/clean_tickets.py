"""Raw tickets (JSON lines, nested) -> one clean, typed row per ticket."""

import sys

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

RAW = sys.argv[1] if len(sys.argv) > 1 else "/data/spark-kata/raw"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/data/spark-kata/out"

LINE = T.StructType([
    T.StructField("product_id", T.StringType()),
    T.StructField("quantity", T.IntegerType()),
    T.StructField("unit_price", T.StringType()),
])
SCHEMA = T.StructType([
    T.StructField("ticket_id", T.StringType()),
    T.StructField("location_id", T.StringType()),
    T.StructField("business_date", T.StringType()),  # dirty columns come in as text
    T.StructField("status", T.StringType()),
    T.StructField("total", T.StringType()),
    T.StructField("updated_at", T.TimestampType()),
    T.StructField("lines", T.ArrayType(LINE)),
])

spark = SparkSession.builder.getOrCreate()
raw = spark.read.schema(SCHEMA).json(f"{RAW}/tickets.jsonl")

typed = raw.select(
    "ticket_id",
    F.coalesce(F.nullif(F.trim("location_id"), F.lit("")), F.lit("UNKNOWN")).alias("location_id"),
    F.coalesce(F.try_to_date("business_date", "yyyy-MM-dd"),
               F.try_to_date("business_date", "dd/MM/yyyy")).alias("business_date"),
    F.lower(F.trim("status")).alias("status"),
    F.regexp_replace("total", ",", ".").try_cast("decimal(10,2)").alias("total"),
    "updated_at",
    "lines",
).where("ticket_id is not null and total is not null")

latest = Window.partitionBy("ticket_id").orderBy(F.col("updated_at").desc())
tickets = (typed.withColumn("n", F.row_number().over(latest))
           .where("n = 1").drop("n"))

tickets.write.mode("overwrite").parquet(f"{OUT}/tickets")
print(f"tickets: {spark.read.parquet(f'{OUT}/tickets').count()} rows")
