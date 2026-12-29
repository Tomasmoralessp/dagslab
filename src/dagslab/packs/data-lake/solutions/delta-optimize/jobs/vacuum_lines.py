"""Delete from disk the files that no version within the retention needs."""

import sys

from pyspark.sql import SparkSession

SAFE_HOURS = 168  # 7 days, the default of Delta

args = [a for a in sys.argv[1:] if a != "--force"]
table, hours = args[0], int(args[1]) if len(args) > 1 else SAFE_HOURS
force = "--force" in sys.argv

if hours < SAFE_HOURS and not force:
    sys.exit(f"{hours} h is less than {SAFE_HOURS} h: it would break time travel and long-running "
             "readers. Add --force if you really mean it")

spark = SparkSession.builder.getOrCreate()
if force:
    spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "false")
spark.sql(f"vacuum delta.`{table}` retain {hours} hours")
