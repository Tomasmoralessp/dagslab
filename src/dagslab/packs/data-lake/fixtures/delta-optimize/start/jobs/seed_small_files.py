"""Given: load the sale lines the way a job that runs every few minutes would, in 24 small commits.

    python /jobs/seed_small_files.py <csv> <table>
"""

import shutil
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

CSV = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-optimize/raw/lines.csv"
TABLE = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-optimize/lines"
COMMITS = 24

shutil.rmtree(TABLE, ignore_errors=True)
spark = SparkSession.builder.getOrCreate()
lines = (spark.read.option("header", True)
         .schema("line_id string, ticket_id string, business_date date, location_id string, "
                 "product_id string, quantity int, line_total decimal(10,2)")
         .csv(CSV)
         .withColumn("part", F.pmod(F.xxhash64("line_id"), F.lit(COMMITS))))
for n in range(COMMITS):
    (lines.where(F.col("part") == n).drop("part").coalesce(1)
     .write.format("delta").mode("append").save(TABLE))
print(f"{TABLE}: {COMMITS} commits")
