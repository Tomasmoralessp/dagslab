"""Undo a batch: put the table back as it was just before that batch was first loaded."""

import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

TABLE, BATCH = sys.argv[1], sys.argv[2]

spark = SparkSession.builder.getOrCreate()
first = (spark.sql(f"describe history delta.`{TABLE}`")
         .where(F.col("userMetadata") == BATCH)
         .agg(F.min("version")).collect()[0][0])
if first is None or first == 0:
    sys.exit(f"no version of {TABLE} to go back to before batch {BATCH}")

spark.sql(f"restore table delta.`{TABLE}` to version as of {first - 1}").show()
print(f"{TABLE} is back at version {first - 1}")
