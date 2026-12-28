"""Load into bronze the files that have arrived since the last run, each one exactly once."""

import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

LANDING, TABLE, CHECKPOINT = sys.argv[1:4]
SCHEMA = ("ticket_id string, location_id string, business_date date, status string, "
          "total decimal(10,2), updated_at timestamp, _rescued string")

spark = SparkSession.builder.getOrCreate()

files = (spark.readStream
         .schema(SCHEMA)
         .option("columnNameOfCorruptRecord", "_rescued")
         .option("pathGlobFilter", "*.jsonl")
         .option("maxFileAge", "3650d")  # by default, files dated 7 days before the newest are skipped
         .json(LANDING))
bronze = files.select("*", F.col("_metadata.file_name").alias("_source_file"),
                      F.current_timestamp().alias("_ingested_at"))

query = (bronze.writeStream.format("delta")
         .option("checkpointLocation", CHECKPOINT)
         .trigger(availableNow=True)
         .start(TABLE))
query.awaitTermination()
print(f"new rows: {sum(p['numInputRows'] for p in query.recentProgress)}")
