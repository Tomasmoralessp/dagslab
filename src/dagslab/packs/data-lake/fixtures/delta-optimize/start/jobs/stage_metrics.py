"""Given: read from the Spark UI how a query split its shuffle among tasks.

Mark the query with spark.addTag("name") before the action and spark.removeTag("name") after it.
Then stages("name") returns one dict per stage that read from a shuffle:
    {"stage": 7, "tasks": 8, "total": 1200, "median": 10, "max": 900}   (records read)
The numbers are the ones in http://localhost:4040, in the Summary Metrics table of each stage.
"""

import json
from urllib.request import urlopen

API = "http://localhost:4040/api/v1/applications"


def _get(path=""):
    with urlopen(API + path) as r:
        return json.load(r)


def stages(tag):
    app = _get()[0]["id"]
    jobs = [j for j in _get(f"/{app}/jobs") if any(t.endswith(f"_{tag}") for t in j["jobTags"])]
    last = max(int(j["jobId"]) for j in jobs)  # the most recent query with that tag
    mine = {s for j in jobs if int(j["jobId"]) == last for s in j["stageIds"]}
    out = []
    for s in _get(f"/{app}/stages?status=complete&withSummaries=true&quantiles=0.5,1.0"):
        if s["stageId"] in mine and s["shuffleReadRecords"]:
            median, top = s["taskMetricsDistributions"]["shuffleReadMetrics"]["readRecords"]
            out.append({"stage": s["stageId"], "tasks": s["numTasks"],
                        "total": s["shuffleReadRecords"], "median": int(median), "max": int(top)})
    return sorted(out, key=lambda s: s["stage"])
