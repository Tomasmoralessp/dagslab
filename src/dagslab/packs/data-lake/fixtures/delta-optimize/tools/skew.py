"""Used by the checks: the numbers in stages.csv are real and salting spread the work."""
import csv
import json
import sys
from urllib.request import urlopen

API = "http://localhost:4040/api/v1/applications"
with open(sys.argv[1], newline="") as f:
    rows = {r["strategy"]: {k: float(v) for k, v in r.items() if k != "strategy"}
            for r in csv.DictReader(f)}
if set(rows) != {"naive", "salted"}:
    sys.exit(f"stages.csv tiene que tener las filas naive y salted, y tiene {sorted(rows)}")
for name, r in rows.items():
    if r["tasks"] != 8:
        sys.exit(f"{name}: la etapa tiene {r['tasks']:.0f} tareas y se esperaban 8. "
                 "¿Has puesto spark.sql.shuffle.partitions a 8 y desactivado AQE?")
app = json.load(urlopen(API))[0]["id"]
real = set()
for s in json.load(urlopen(f"{API}/{app}/stages?status=complete&withSummaries=true&quantiles=0.5,1.0")):
    if s["shuffleReadRecords"]:
        real.add(tuple(int(x) for x in s["taskMetricsDistributions"]["shuffleReadMetrics"]["readRecords"]))
for name, r in rows.items():
    if (int(r["median_records"]), int(r["max_records"])) not in real:
        sys.exit(f"{name}: ninguna etapa de la Spark UI tiene esa mediana y ese máximo")
naive, salted = rows["naive"]["max_records"], rows["salted"]["max_records"]
if naive < int(sys.argv[2]):
    sys.exit(f"naive: la tarea más cargada lee {naive:.0f} filas. No es la etapa del join, o el join "
             "ha sido broadcast: pon spark.sql.autoBroadcastJoinThreshold a -1")
if salted > 0.6 * naive:
    sys.exit(f"salted: la tarea más cargada sigue leyendo {salted:.0f} filas de las {naive:.0f} de naive. "
             "La clave del join tiene que incluir la sal en los dos lados")
