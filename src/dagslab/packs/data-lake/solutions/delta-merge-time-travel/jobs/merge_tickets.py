"""Upsert one batch of ticket changes into a Delta table. Safe to repeat."""

import sys
from pathlib import Path

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

SOURCE, TABLE = sys.argv[1], sys.argv[2]
SCHEMA = ("ticket_id string, location_id string, business_date date, status string, "
          "total decimal(10,2), updated_at timestamp")

spark = SparkSession.builder.getOrCreate()
# every commit of this session carries the name of the batch: see DESCRIBE HISTORY
spark.conf.set("spark.databricks.delta.commitInfo.userMetadata", Path(SOURCE).stem)

spark.sql(f"create table if not exists delta.`{TABLE}` ({SCHEMA}) using delta")

latest = Window.partitionBy("ticket_id").orderBy(F.col("updated_at").desc())
(spark.read.option("header", True).schema(SCHEMA).csv(SOURCE)
 .withColumn("n", F.row_number().over(latest)).where("n = 1").drop("n")
 .createOrReplaceTempView("changes"))

result = spark.sql(f"""
    merge into delta.`{TABLE}` t
    using changes s
    on t.ticket_id = s.ticket_id
    when matched and s.updated_at > t.updated_at and s.status = 'void' then delete
    when matched and s.updated_at > t.updated_at then update set *
    when not matched and s.status <> 'void' then insert *
""")
result.show()
