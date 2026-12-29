"""Used by the checks: what a Delta table looks like on disk and in its metadata, as CSV."""
import csv
import sys
from pathlib import Path

from pyspark.sql import SparkSession

table, out, wanted = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
spark = SparkSession.builder.getOrCreate()
detail = spark.sql(f"describe detail delta.`{table}`").collect()[0]
history = spark.sql(f"describe history delta.`{table}`").collect()
optimize = [h for h in history if h["operation"] == "OPTIMIZE"]
files = [p for p in Path(table).rglob("*.parquet") if "_delta_log" not in p.parts]
facts = {
    "rows": spark.read.format("delta").load(table).count(),
    "live_files": detail["numFiles"],
    "dead_files_on_disk": "yes" if len(files) > detail["numFiles"] else "no",
    "clustered_by": " ".join(detail["clusteringColumns"] or []),
    "zorder_by": optimize[0]["operationParameters"].get("zOrderBy", "") if optimize else "",
    "optimized": "yes" if optimize else "no",
    "append_only": detail["properties"].get("delta.appendOnly", "false"),
}
with open(out, "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["fact", "value"])
    w.writerows([name, facts[name]] for name in wanted)
