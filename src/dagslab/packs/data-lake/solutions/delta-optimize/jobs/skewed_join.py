"""The same join twice, as it comes and salted, with the numbers of its busiest stage."""

import csv
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from stage_metrics import stages

TABLE = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-optimize/lines"
TARGETS = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-optimize/raw/targets.csv"
OUT = sys.argv[3] if len(sys.argv) > 3 else "/data/delta-optimize"
SALTS = 16

spark = SparkSession.builder.getOrCreate()
spark.conf.set("spark.sql.adaptive.enabled", "false")  # see the plan as written
spark.conf.set("spark.sql.autoBroadcastJoinThreshold", "-1")  # pretend that targets is big
spark.conf.set("spark.sql.shuffle.partitions", "8")

lines = spark.read.format("delta").load(TABLE)
targets = (spark.read.option("header", True)
           .schema("location_id string, target decimal(12,2)").csv(TARGETS))


def totals(joined):
    return (joined.groupBy("location_id", "target")
            .agg(F.sum("line_total").cast("decimal(12,2)").alias("revenue"))
            .orderBy("location_id").select("location_id", "revenue", "target"))


def run(strategy, df):
    spark.addTag(strategy)
    rows = df.collect()
    spark.removeTag(strategy)
    busiest = max(stages(strategy), key=lambda s: s["total"])
    return rows, [strategy, busiest["tasks"], busiest["median"], busiest["max"]]


naive_rows, naive = run("naive", totals(lines.join(targets, "location_id")))

salted_lines = lines.withColumn("salt", F.pmod(F.xxhash64("line_id"), F.lit(SALTS)).cast("int"))
salted_targets = targets.withColumn("salt", F.explode(F.sequence(F.lit(0), F.lit(SALTS - 1))))
salted_rows, salted = run("salted",
                          totals(salted_lines.join(salted_targets, ["location_id", "salt"])))
assert naive_rows == salted_rows, "salting changed the result"


def save(name, header, rows):
    with open(f"{OUT}/{name}.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


save("totals", ["location_id", "revenue", "target"], salted_rows)
save("stages", ["strategy", "tasks", "median_records", "max_records"], [naive, salted])
