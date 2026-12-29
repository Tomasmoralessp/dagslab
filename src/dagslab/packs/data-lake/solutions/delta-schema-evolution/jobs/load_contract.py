"""Load one daily file under a contract: known new columns enter, bad rows go to quarantine,
anything the contract does not know stops the load."""

import csv
import sys
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

SOURCE, TABLE, QUARANTINE = sys.argv[1:4]
DAY = Path(SOURCE).stem

REQUIRED = {"ticket_id": "string", "location_id": "string", "business_date": "date",
            "status": "string", "total": "decimal(10,2)", "updated_at": "timestamp"}
OPTIONAL = {"channel": "string"}
RENAMED = {"total_amount": "total"}
CONSTRAINTS = {"non_negative_total": "total >= 0",
               "known_status": "status in ('open', 'paid', 'void')"}

with open(SOURCE, newline="") as f:
    header = next(csv.reader(f))
columns = [RENAMED.get(c, c) for c in header]
unknown = set(columns) - set(REQUIRED) - set(OPTIONAL)
missing = set(REQUIRED) - set(columns)
if unknown or missing:
    sys.exit(f"{SOURCE} breaks the contract: unknown {sorted(unknown)}, missing {sorted(missing)}")

spark = SparkSession.builder.getOrCreate()
spark.sql(f"create table if not exists delta.`{TABLE}` "
          f"({', '.join(f'{c} {t}' for c, t in REQUIRED.items())}) using delta")
properties = spark.sql(f"describe detail delta.`{TABLE}`").collect()[0]["properties"]
for name, rule in CONSTRAINTS.items():
    if f"delta.constraints.{name}" not in properties:
        spark.sql(f"alter table delta.`{TABLE}` add constraint {name} check ({rule})")

raw = spark.read.option("header", True).csv(SOURCE).toDF(*columns)  # all text
types = {**REQUIRED, **OPTIONAL}
typed = raw.select(
    *[F.col(c).try_cast(types[c]).alias(c) for c in columns],
    F.when(F.expr(" or ".join(
        f"({c} is not null and try_cast({c} as {types[c]}) is null)" for c in columns)), "bad_type")
    .alias("type_error"))
checked = typed.withColumn("reason", F.coalesce(
    "type_error",
    F.when(F.expr("ticket_id is null or total is null"), "missing_value"),
    F.when(~F.expr(CONSTRAINTS["non_negative_total"]), "negative_total"),
    F.when(~F.expr(CONSTRAINTS["known_status"]), "unknown_status"))).drop("type_error")

(checked.where("reason is null").drop("reason")
 .write.format("delta").mode("overwrite").option("replaceWhere", f"business_date = '{DAY}'")
 .option("mergeSchema", "true").save(TABLE))
(checked.where("reason is not null")
 .select(F.lit(DAY).cast("date").alias("batch"), "ticket_id", "reason")
 .write.format("delta").mode("overwrite").partitionBy("batch")
 .option("replaceWhere", f"batch = '{DAY}'").save(QUARANTINE))
