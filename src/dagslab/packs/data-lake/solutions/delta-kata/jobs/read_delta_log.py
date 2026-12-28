"""What each commit did, read straight from _delta_log: plain JSON, no Spark."""

import csv
import json
import sys
from pathlib import Path

TABLE = Path(sys.argv[1] if len(sys.argv) > 1 else "/data/delta-kata/tickets")
OUT = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-kata/log.csv"

rows = []
for commit in sorted((TABLE / "_delta_log").glob("*.json")):
    operation, added, removed, records = "", 0, 0, 0
    for line in commit.read_text().splitlines():
        action = json.loads(line)
        if "commitInfo" in action:
            operation = action["commitInfo"]["operation"]
        elif "add" in action:
            added += 1
            records += json.loads(action["add"]["stats"])["numRecords"]
        elif "remove" in action:
            removed += 1
    rows.append([int(commit.stem), operation, added, removed, records])

with open(OUT, "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["version", "operation", "files_added", "files_removed", "rows_added"])
    w.writerows(rows)
