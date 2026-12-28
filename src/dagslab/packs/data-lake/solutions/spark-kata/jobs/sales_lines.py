"""Clean tickets + products -> one row per line sold."""

import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

RAW = sys.argv[1] if len(sys.argv) > 1 else "/data/spark-kata/raw"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/data/spark-kata/out"

spark = SparkSession.builder.getOrCreate()
tickets = spark.read.parquet(f"{OUT}/tickets").where("status = 'paid'")
products = (spark.read.option("header", True)
            .schema("product_id string, name string, category string, unit_price decimal(10,2), "
                    "vat_rate decimal(4,2), updated_at timestamp")
            .csv(f"{RAW}/products.csv")
            .select("product_id", F.col("name").alias("product_name"), "category"))

lines = (tickets
         .select("ticket_id", "business_date", "location_id", F.posexplode("lines"))
         .select("ticket_id", (F.col("pos") + 1).alias("line_number"), "business_date",
                 "location_id", F.col("col.product_id").alias("product_id"),
                 F.col("col.quantity").alias("quantity"),
                 (F.col("col.quantity") * F.col("col.unit_price").cast("decimal(10,2)"))
                 .cast("decimal(10,2)").alias("line_total")))

# left: a product missing from the catalogue must not make its sales disappear
sales = (lines.join(F.broadcast(products), "product_id", "left")
         .fillna("UNKNOWN", ["product_name", "category"]))

sales.explain()
sales.write.mode("overwrite").parquet(f"{OUT}/sales")
