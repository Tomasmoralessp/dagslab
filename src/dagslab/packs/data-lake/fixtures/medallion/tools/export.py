"""Used by the checks: write the result of a Spark SQL query as CSV."""
import csv
import sys

from pyspark.sql import SparkSession

rows = SparkSession.builder.getOrCreate().sql(sys.argv[1])
with open(sys.argv[2], "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(rows.columns)
    w.writerows(rows.collect())
