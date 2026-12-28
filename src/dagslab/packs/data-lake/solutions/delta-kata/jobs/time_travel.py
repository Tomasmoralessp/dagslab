"""Every version of the table side by side, and what changed between the last two."""

import csv
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

TABLE = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-kata/tickets"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-kata"

spark = SparkSession.builder.getOrCreate()


def save(name, df):
    with open(f"{OUT}/{name}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(df.columns)
        w.writerows(df.collect())


def version(n):
    return spark.read.format("delta").option("versionAsOf", n).load(TABLE)


history = spark.sql(f"describe history delta.`{TABLE}`").orderBy("version").collect()
summary = None
for h in history:
    one = version(h["version"]).agg(
        F.lit(h["version"]).alias("version"),
        F.lit(h["operationParameters"]["mode"]).alias("mode"),
        F.count("*").alias("tickets"),
        F.sum(F.when(F.col("status") == "paid", F.col("total"))).alias("paid_total"))
    summary = one if summary is None else summary.unionAll(one)
save("versions", summary.orderBy("version"))

last = history[-1]["version"]
old, new = version(last - 1).alias("old"), version(last).alias("new")
save("changes", old.join(new, "ticket_id")
     .where("old.status <> new.status or old.total <> new.total")
     .selectExpr("ticket_id", "old.status as old_status", "new.status as new_status",
                 "old.total as old_total", "new.total as new_total")
     .orderBy("ticket_id"))
