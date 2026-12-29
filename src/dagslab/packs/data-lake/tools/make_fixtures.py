"""Fixtures of the data-lake pack. Same code, same bytes:

    python src/dagslab/packs/data-lake/tools/make_fixtures.py [mission-id ...]

Inputs come from dagslab.datasets.billing. Expected outputs are computed here in plain
Python, never with Spark, so that a wrong solution cannot validate itself.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from random import Random
from typing import Any

from dagslab.datasets.billing import generate, split_by, write_csv, write_jsonl

PACK = Path(__file__).resolve().parents[1]
FIXTURES = PACK / "fixtures"
STACK = PACK / "solutions" / "spark-kata"
STACK_FILES = ("docker-compose.yaml", "spark/Dockerfile", "spark/spark-defaults.conf", "env.example")
CENT = Decimal("0.01")

Row = dict[str, Any]
MAKERS: dict[str, Callable[[Path], None]] = {}

EXPORT = '''\
"""Used by the checks: write the result of a Spark SQL query as CSV."""
import csv
import sys

from pyspark.sql import SparkSession

rows = SparkSession.builder.getOrCreate().sql(sys.argv[1])
with open(sys.argv[2], "w", newline="") as f:
    w = csv.writer(f, lineterminator="\\n")
    w.writerow(rows.columns)
    w.writerows(rows.collect())
'''


CONSTRAINTS = '''\
"""Used by the checks: a row that breaks a CHECK constraint must not get into the table."""
import sys

from pyspark.sql import SparkSession

TABLE = sys.argv[1]
GOOD = {"ticket_id": "'CHECK'", "business_date": "date'2020-01-01'", "status": "'paid'", "total": "1"}
spark = SparkSession.builder.getOrCreate()
types = dict(spark.read.format("delta").load(TABLE).dtypes)
for name, bad in (("non_negative_total", {"total": "-1"}), ("known_status", {"status": "'nope'"})):
    row = ", ".join(f"cast({v} as {types[c]}) as {c}" for c, v in {**GOOD, **bad}.items())
    try:
        spark.sql(f"select {row}").write.format("delta").mode("append").save(TABLE)
    except Exception as e:
        if name.lower() not in str(e).lower():
            sys.exit(f"la fila mala falla, pero no por la constraint {name}: {str(e)[:300]}")
    else:
        spark.sql(f"delete from delta.`{TABLE}` where ticket_id = 'CHECK'")
        sys.exit(f"ha entrado una fila que {name} tendría que rechazar: falta esa CHECK constraint")
'''


TABLE_FACTS = '''\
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
    w = csv.writer(f, lineterminator="\\n")
    w.writerow(["fact", "value"])
    w.writerows([name, facts[name]] for name in wanted)
'''

SEED_LINES = '''\
"""Given: load the sale lines the way a job that runs every few minutes would, in 24 small commits.

    python /jobs/seed_small_files.py <csv> <table>
"""

import shutil
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

CSV = sys.argv[1] if len(sys.argv) > 1 else "/data/delta-optimize/raw/lines.csv"
TABLE = sys.argv[2] if len(sys.argv) > 2 else "/data/delta-optimize/lines"
COMMITS = 24

shutil.rmtree(TABLE, ignore_errors=True)
spark = SparkSession.builder.getOrCreate()
lines = (spark.read.option("header", True)
         .schema("line_id string, ticket_id string, business_date date, location_id string, "
                 "product_id string, quantity int, line_total decimal(10,2)")
         .csv(CSV)
         .withColumn("part", F.pmod(F.xxhash64("line_id"), F.lit(COMMITS))))
for n in range(COMMITS):
    (lines.where(F.col("part") == n).drop("part").coalesce(1)
     .write.format("delta").mode("append").save(TABLE))
print(f"{TABLE}: {COMMITS} commits")
'''

STAGE_METRICS = '''\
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
'''

SKEW = '''\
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
'''


EXPORT_LAKE = '''\
#!/usr/bin/env bash
# Used by the checks: silver and gold of the lake $1 as CSV files in $2.
set -euo pipefail
save() { python "$(dirname "$0")/export.py" "$1" "$out/$2.csv"; }
lake=$1 out=$2
mkdir -p "$out"
save "select ticket_id, location_id, business_date, status, total
        from delta.\\`$lake/silver/tickets\\` order by ticket_id" tickets
save "select ticket_id, reason from delta.\\`$lake/silver/quarantine\\` order by ticket_id" quarantine
save "select business_date, location_id, location_name, tickets, revenue, avg_ticket
        from delta.\\`$lake/gold/daily_sales\\` order by business_date, location_id" daily_sales
save "select business_date, category, units, revenue
        from delta.\\`$lake/gold/category_sales\\` order by business_date, category" category_sales
'''


def maker(mission: str) -> Callable[[Callable[[Path], None]], Callable[[Path], None]]:
    def deco(fn: Callable[[Path], None]) -> Callable[[Path], None]:
        MAKERS[mission] = fn
        return fn
    return deco


def table(path: Path, header: str, rows: Iterable[Iterable[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split(","))
        w.writerows(rows)


def ship_stack(root: Path) -> None:
    """The Spark service that the learner wrote in spark-kata, for whoever starts later."""
    for name in STACK_FILES:
        dst = root / "start" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STACK / name, dst)


# -- spark-kata ------------------------------------------------------------------------

def _kata_raw(seed: int, variant: str) -> tuple[list[Row], list[Row]]:
    data = generate(seed=seed, days=3, locations=3, tickets_per_shift=5, variant=variant)
    rng = Random(seed)
    lines = split_by(data["ticket_lines"], "ticket_id")
    raw = []
    for i, t in enumerate(data["tickets"]):
        r: Row = {k: t[k] for k in ("ticket_id", "location_id", "business_date", "status",
                                    "total", "updated_at")}
        r["lines"] = [{"product_id": ln["product_id"], "quantity": int(ln["quantity"]),
                       "unit_price": ln["unit_price"]} for ln in lines[t["ticket_id"]]]
        x = rng.random()
        if x < 0.10:
            r["status"] = f" {r['status'].upper()}"
        elif x < 0.20:
            r["total"] = r["total"].replace(".", ",")
        elif x < 0.28:
            r["business_date"] = f"{date.fromisoformat(r['business_date']):%d/%m/%Y}"
        elif x < 0.34:
            r["location_id"] = None if i % 2 else " "
        elif x < 0.38:
            r["total"] = "n/a"
        elif x < 0.41:
            r["ticket_id"] = None
        raw.append(r)
    raw += [raw[3], raw[20]]  # the very same row exported twice
    rng.shuffle(raw)
    products = [p for p in data["products"] if p["product_id"] != "P009"]  # sold, not in the list
    return raw, products


def _kata_expected(raw: list[Row], products: list[Row], out: Path) -> None:
    clean: dict[str, Row] = {}
    for r in raw:
        try:
            total = Decimal(r["total"].replace(",", "."))
        except ArithmeticError:
            continue
        if r["ticket_id"] is None:
            continue
        day = r["business_date"]
        if "/" in day:
            day = "-".join(reversed(day.split("/")))
        row = {**r, "total": total, "business_date": day, "status": r["status"].strip().lower(),
               "location_id": (r["location_id"] or "").strip() or "UNKNOWN"}
        old = clean.get(r["ticket_id"])
        if old is None or row["updated_at"] > old["updated_at"]:
            clean[r["ticket_id"]] = row
    tickets = [clean[k] for k in sorted(clean)]
    table(out / "tickets.csv", "ticket_id,location_id,business_date,status,total,updated_at,lines",
          ([t["ticket_id"], t["location_id"], t["business_date"], t["status"], t["total"],
            t["updated_at"].replace("T", " ").rstrip("Z"), len(t["lines"])] for t in tickets))
    names = {p["product_id"]: p for p in products}
    sales = []
    for t in tickets:
        if t["status"] != "paid":
            continue
        for n, ln in enumerate(t["lines"], 1):
            p = names.get(ln["product_id"], {"name": "UNKNOWN", "category": "UNKNOWN"})
            sales.append([t["ticket_id"], n, t["business_date"], t["location_id"], ln["product_id"],
                          p["name"], p["category"], ln["quantity"],
                          ln["quantity"] * Decimal(ln["unit_price"])])
    table(out / "sales.csv", "ticket_id,line_number,business_date,location_id,product_id,"
          "product_name,category,quantity,line_total", sales)
    groups = defaultdict(list)
    for s in sales:
        groups[s[2], s[3]].append(s)
    report = []
    for key, rows in sorted(groups.items()):
        n, revenue = len({s[0] for s in rows}), sum(s[8] for s in rows)
        report.append([*key, n, sum(s[7] for s in rows), revenue,
                       (revenue / n).quantize(CENT, ROUND_HALF_UP), len({s[4] for s in rows})])
    table(out / "daily.csv", "business_date,location_id,tickets,units,revenue,avg_ticket,"
          "approx_products", report)


@maker("spark-kata")
def spark_kata(root: Path) -> None:
    for raw_dir, out_dir, seed, variant in (
            (root / "start/data/spark-kata/raw", root / "expected/visible", 11, "duplicates"),
            (root / "variants/raw", root / "expected/variant", 23, "duplicates")):
        raw, products = _kata_raw(seed, variant)
        write_jsonl(raw, raw_dir / "tickets.jsonl")
        write_csv(products, raw_dir / "products.csv")
        _kata_expected(raw, products, out_dir)


# -- delta-kata ------------------------------------------------------------------------

TICKET = ("ticket_id", "location_id", "business_date", "status", "total", "updated_at")


def _pick(row: Row, *names: str) -> Row:
    return {n: row[n] for n in names}


def _paid(rows: Iterable[Row]) -> Decimal:
    return sum((Decimal(r["total"]) for r in rows if r["status"] == "paid"), Decimal(0))


@maker("delta-kata")
def delta_kata(root: Path) -> None:
    for raw, out, seed in ((root / "start/data/delta-kata/raw", root / "expected/visible", 31),
                           (root / "variants/raw", root / "expected/variant", 47)):
        rng = Random(seed)
        tickets = [_pick(t, *TICKET) for t in generate(seed=seed, days=2, locations=2)["tickets"]]
        days = split_by(tickets, "business_date")
        snapshot, changes = [], []
        for t in tickets:  # the source fixed some tickets afterwards
            new = dict(t)
            if rng.random() < 0.15:
                if t["status"] == "paid" and rng.random() < 0.5:
                    new["status"] = "void"
                else:
                    new["total"] = str(Decimal(t["total"]) + 5)
                new["updated_at"] = "2026-12-03T09:00:00Z"
                changes.append([t["ticket_id"], t["status"], new["status"], t["total"], new["total"]])
            snapshot.append(new)
        for day, rows in days.items():
            write_csv(rows, raw / f"{day}.csv")
        write_csv(snapshot, raw / "snapshot.csv")
        first, second = days.values()
        table(out / "log.csv", "version,operation,files_added,files_removed,rows_added",
              [[0, "WRITE", 1, 0, len(first)], [1, "WRITE", 1, 0, len(second)],
               [2, "WRITE", 1, 2, len(snapshot)]])
        table(out / "versions.csv", "version,mode,tickets,paid_total",
              [[0, "Overwrite", len(first), _paid(first)],
               [1, "Append", len(tickets), _paid(tickets)],
               [2, "Overwrite", len(snapshot), _paid(snapshot)]])
        table(out / "changes.csv", "ticket_id,old_status,new_status,old_total,new_total", changes)

# -- delta-merge-time-travel -------------------------------------------------------------

def _merge(state: dict[str, Row], batch: list[Row]) -> None:
    """The contract of the merge, row by row: newest change of each ticket, voids leave."""
    newest: dict[str, Row] = {}
    for r in batch:
        if r["ticket_id"] not in newest or r["updated_at"] > newest[r["ticket_id"]]["updated_at"]:
            newest[r["ticket_id"]] = r
    for tid, r in newest.items():
        if tid in state and r["updated_at"] <= state[tid]["updated_at"]:
            continue
        if r["status"] == "void":
            state.pop(tid, None)
        else:
            state[tid] = r


def _tickets_csv(path: Path, state: dict[str, Row]) -> None:
    table(path, ",".join(TICKET), ([r[c].replace("T", " ").rstrip("Z") if c == "updated_at"
                                    else r[c] for c in TICKET] for _, r in sorted(state.items())))


@maker("delta-merge-time-travel")
def delta_merge(root: Path) -> None:
    for raw, out, seed in ((root / "start/data/delta-merge", root / "expected/visible", 53),
                           (root / "variants/raw", root / "expected/variant", 61)):
        rng = Random(seed)
        data = generate(seed=seed, days=4, locations=2, tickets_per_shift=5, variant="duplicates")
        batches = split_by([_pick(t, *TICKET) for t in data["tickets"]], "business_date")
        names = list(batches)
        for i, day in enumerate(names[1:], 1):  # each export also brings changes of older tickets
            for old in batches[names[i - 1]]:
                if old["status"] == "paid" and rng.random() < 0.2:
                    void = rng.random() < 0.5
                    batches[day].append({**old, "status": "void" if void else "paid",
                                         "total": old["total"] if void
                                         else str(Decimal(old["total"]) + 2),
                                         "updated_at": f"{day}T10:00:00Z"})
            rng.shuffle(batches[day])
        third = names[2]
        bad = [{**r, "total": str(Decimal(r["total"]) * 100)} for r in batches[third]]
        for day in names:
            write_csv(bad if day == third else batches[day], raw / f"landing/{day}.csv")
        write_csv(batches[third], raw / f"fixed/{third}.csv")
        state: dict[str, Row] = {}
        for i, day in enumerate(names, 1):
            _merge(state, batches[day])
            if i in (2, 4):
                _tickets_csv(out / f"after-{i}.csv", state)
        if seed == 61:  # an old export of tickets that are still in the table, sent again
            stale = [{**r, "total": "1.00", "updated_at": f"{r['business_date']}T00:00:01Z"}
                     for _, r in sorted(state.items())[:6]]
            write_csv(stale, raw / "stale.csv")


# -- delta-schema-evolution ---------------------------------------------------------------

@maker("delta-schema-evolution")
def schema_evolution(root: Path) -> None:
    (root / "tools/constraints.py").write_text(CONSTRAINTS)
    (root / "expected").mkdir()
    (root / "expected/columns.txt").write_text(
        "business_date date\nlocation_id string\nstatus string\nticket_id string\n"
        "total decimal(10,2)\nupdated_at timestamp\n")
    for raw, out, seed in ((root / "start/data/delta-schema/landing", root / "expected/visible", 67),
                           (root / "variants/landing", root / "expected/variant", 71)):
        rng = Random(seed)
        old, new = (split_by(generate(seed=seed, days=5, locations=2, tickets_per_shift=4,
                                      variant=v)["tickets"], "business_date")
                    for v in ("clean", "schema-change"))
        names = list(old)
        files = {d: [_pick(t, *TICKET) for t in old[d]] for d in names[:2]}
        for d in names[2:]:
            files[d] = [{k: v for k, v in t.items() if k not in ("shift_id", "opened_at")} for t in new[d]]
        files[names[3]] = [{**t, "tip": "1.00"} for t in files[names[3]]]  # nobody announced it
        bad = {names[1]: ("12,50 EUR", "bad_type"), names[4]: ("-8.00", "negative_total")}
        good, rejected = [], []
        for d in names:
            amount = "total" if "total" in files[d][0] else "total_amount"
            for i, t in enumerate(files[d]):
                reason = None
                if d in bad and i in (2, 5):
                    t[amount], reason = bad[d]
                elif d == names[4] and i == 7:
                    t["status"], reason = "refunded", "unknown_status"
                elif d == names[4] and i == 8:
                    t["ticket_id"], reason = "", "missing_value"
                elif d == names[0] and i == 1:
                    t["updated_at"], reason = "yesterday", "bad_type"
                if d == names[3]:
                    continue
                if reason:
                    rejected.append([d, t["ticket_id"], reason])
                else:
                    good.append([t["ticket_id"], t["business_date"], t["status"], t[amount],
                                 t.get("channel", "")])
            rng.shuffle(files[d])
            if seed == 71 and d in (names[1], names[4]):  # same columns, another order
                files[d] = [dict(reversed(t.items())) for t in files[d]]
            write_csv(files[d], raw / f"{d}.csv")
        table(out / "tickets.csv", "ticket_id,business_date,status,total,channel", sorted(good))
        table(out / "quarantine.csv", "batch,ticket_id,reason",
              sorted(rejected, key=lambda r: (r[0], r[2], r[1])))


# -- incremental-ingest -------------------------------------------------------------------

@maker("incremental-ingest")
def incremental_ingest(root: Path) -> None:
    for raw, out, seed in ((root / "start/data/ingest/landing", root / "expected/visible", 73),
                           (root / "variants/landing", root / "expected/variant", 79)):
        data = generate(seed=seed, days=3, locations=2, tickets_per_shift=7, variant="late")
        days = split_by([_pick(t, *TICKET, "delivered_on") for t in data["tickets"]], "business_date")
        rows = []

        def deliver(name: str, tickets: list[Row], raw: Path = raw, rows: list[Row] = rows) -> None:
            lines = [json.dumps(_pick(t, *TICKET)) for t in tickets]
            broken = {}
            if name in ("2026-12-01", "2026-12-03"):
                broken[3] = lines[3][:60]  # cut half way
                lines[3] = broken[3]
                broken[6] = lines[6].replace(tickets[6]["total"], "free")
                lines[6] = broken[6]
            (raw / f"{name}.jsonl").write_text("\n".join(lines) + "\n")
            for i, t in enumerate(tickets):
                rows.append([f"{name}.jsonl", "" if i in broken else t["ticket_id"],
                             "" if i in broken else t["total"], broken.get(i, "")])

        raw.mkdir(parents=True)
        names = list(days)
        for d in names:
            deliver(d, [t for t in days[d] if t["delivered_on"] == d])
            if d == names[1]:
                (raw / f"{names[2]}.jsonl.tmp").write_text('{"ticket_id": "T9')
        # tickets that a till without network sent days later, in a file of their own
        deliver(f"{names[0]}-late", [t for t in days[names[0]] if t["delivered_on"] != names[0]])
        rows.sort(key=lambda r: (r[0], r[1], r[3]))
        first = [r for r in rows if r[0] == f"{names[0]}.jsonl"]
        table(out / "first.csv", "_source_file,ticket_id,total,_rescued", first)
        table(out / "all.csv", "_source_file,ticket_id,total,_rescued", rows)


# -- delta-optimize -------------------------------------------------------------------------

@maker("delta-optimize")
def delta_optimize(root: Path) -> None:
    (root / "tools/table_facts.py").write_text(TABLE_FACTS)
    (root / "tools/skew.py").write_text(SKEW)
    jobs = root / "start/jobs"
    jobs.mkdir(parents=True)
    (jobs / "seed_small_files.py").write_text(SEED_LINES)
    (jobs / "stage_metrics.py").write_text(STAGE_METRICS)
    for raw, out, seed in ((root / "start/data/delta-optimize/raw", root / "expected/visible", 83),
                           (root / "variants/raw", root / "expected/variant", 89)):
        rng = Random(seed)
        data = generate(seed=seed, days=6, locations=5, tickets_per_shift=9)
        busy = {t["ticket_id"]: "L01" if rng.random() < 0.8 else t["location_id"]
                for t in data["tickets"]}  # one location sells far more than the others
        days = {t["ticket_id"]: t["business_date"] for t in data["tickets"]}
        lines = [{"line_id": ln["line_id"], "ticket_id": ln["ticket_id"],
                  "business_date": days[ln["ticket_id"]], "location_id": busy[ln["ticket_id"]],
                  **_pick(ln, "product_id", "quantity", "line_total")}
                 for ln in data["ticket_lines"]]
        write_csv(lines, raw / "lines.csv")
        targets = [{"location_id": loc["location_id"], "target": f"{_int(rng, 20, 90) * 100}.00"}
                   for loc in data["locations"]]
        write_csv(targets, raw / "targets.csv")
        revenue: dict[str, Decimal] = defaultdict(Decimal)
        for ln in lines:
            revenue[ln["location_id"]] += Decimal(ln["line_total"])
        table(out / "totals.csv", "location_id,revenue,target",
              ([t["location_id"], revenue[t["location_id"]], t["target"]] for t in targets))
        facts = {"seeded": [("live_files", 24), ("optimized", "no")],
                 "compacted": [("rows", len(lines)), ("live_files", 1),
                               ("dead_files_on_disk", "yes"), ("zorder_by", '["product_id"]')],
                 "vacuumed": [("rows", len(lines)), ("live_files", 1), ("dead_files_on_disk", "no")],
                 "clustered": [("rows", len(lines)), ("clustered_by", "business_date product_id"),
                               ("optimized", "yes")]}
        for name, rows in facts.items():
            table(out / f"{name}.csv", "fact,value", rows)


def _int(rng: Random, low: int, high: int) -> int:
    return low + int(rng.random() * (high - low + 1))


# -- medallion and lakehouse-from-airflow -----------------------------------------------------

LINE = ("line_id", "ticket_id", "product_id", "quantity", "line_total")


def _deliveries(seed: int, start: date, days: int, noisy: tuple[int, ...] = ()) -> dict[str, dict]:
    """One folder per day: late tickets, repeated exports, corrections and rows that are wrong.
    On the `noisy` days most of the tickets point to a location that does not exist."""
    rng = Random(seed)
    data = generate(seed=seed, start=start, days=days, locations=3, tickets_per_shift=5,
                    variant="late")
    lines = split_by(data["ticket_lines"], "ticket_id")
    files: dict[str, dict] = {
        d: {"tickets": [], "ticket_lines": [],
            "locations": [_pick(x, "location_id", "name") for x in data["locations"]],
            "products": [_pick(x, "product_id", "category") for x in data["products"]]}
        for d in sorted({t["delivered_on"] for t in data["tickets"]})}
    names = list(files)

    def deliver(day: str, ticket: Row) -> None:
        files[day]["tickets"].append(_pick(ticket, *TICKET))
        files[day]["ticket_lines"] += [_pick(ln, *LINE) for ln in lines[ticket["ticket_id"]]]

    seen: dict[str, int] = defaultdict(int)
    for t in data["tickets"]:
        day = t["delivered_on"]
        i, n = names.index(day), seen[day]
        seen[day] += 1
        nxt = names[i + 1] if i + 1 < len(names) else None
        if i in noisy and n % 3 or n == 4:
            deliver(day, {**t, "location_id": "L99"})
        elif n == 9 and nxt:  # wrong today, right in the next delivery
            deliver(day, {**t, "total": "0.01"})
            deliver(nxt, {**t, "updated_at": f"{nxt}T09:00:00Z"})
        elif n == 12 and nxt and t["status"] == "paid":  # voided the day after
            deliver(day, t)
            deliver(nxt, {**t, "status": "void", "updated_at": f"{nxt}T09:30:00Z"})
        elif rng.random() < 0.12:  # exported twice, the first time still open
            deliver(day, {**t, "status": "open", "updated_at": t["opened_at"]})
            deliver(day, t)
        else:
            deliver(day, t)
    for f in files.values():
        rng.shuffle(f["tickets"])
    return files


def _lakehouse(files: dict[str, dict], days: list[str]) -> dict[str, list[list[Any]]]:
    """Silver and gold after loading those days, whatever the order."""
    current: dict[str, Row] = {}
    lines: dict[str, Row] = {}
    for d in days:
        for t in files[d]["tickets"]:
            if t["updated_at"] > current.get(t["ticket_id"], {"updated_at": ""})["updated_at"]:
                current[t["ticket_id"]] = t
        lines.update({ln["line_id"]: ln for ln in files[d]["ticket_lines"]})
    names = {x["location_id"]: x["name"] for x in files[days[0]]["locations"]}
    category = {x["product_id"]: x["category"] for x in files[days[0]]["products"]}
    per_ticket = split_by(list(lines.values()), "ticket_id")
    silver, quarantine = [], []
    daily: dict[tuple, list[Decimal]] = defaultdict(list)
    sold: dict[tuple, list[Row]] = defaultdict(list)
    for tid, t in sorted(current.items()):
        mine, total = per_ticket[tid], Decimal(t["total"])
        if t["location_id"] not in names:
            quarantine.append([tid, "unknown_location"])
        elif total != sum(Decimal(ln["line_total"]) for ln in mine):
            quarantine.append([tid, "total_mismatch"])
        else:
            silver.append([tid, t["location_id"], t["business_date"], t["status"], total])
            if t["status"] == "paid":
                daily[t["business_date"], t["location_id"]].append(total)
                for ln in mine:
                    sold[t["business_date"], category[ln["product_id"]]].append(ln)
    return {
        "tickets": silver, "quarantine": quarantine,
        "daily_sales": [[d, loc, names[loc], len(v), sum(v),
                         (sum(v) / len(v)).quantize(CENT, ROUND_HALF_UP)]
                        for (d, loc), v in sorted(daily.items())],
        "category_sales": [[d, c, sum(int(x["quantity"]) for x in v),
                            sum(Decimal(x["line_total"]) for x in v)]
                           for (d, c), v in sorted(sold.items())]}


HEADERS = {"tickets": "ticket_id,location_id,business_date,status,total",
           "quarantine": "ticket_id,reason",
           "daily_sales": "business_date,location_id,location_name,tickets,revenue,avg_ticket",
           "category_sales": "business_date,category,units,revenue"}


def _write_deliveries(files: dict[str, dict], landing: Path) -> None:
    for day, tables in files.items():
        for name, rows in tables.items():
            write_csv(rows, landing / day / f"{name}.csv")


def _write_expected(out: Path, tables: dict[str, list[list[Any]]]) -> None:
    for name, rows in tables.items():
        table(out / f"{name}.csv", HEADERS[name], rows)


@maker("medallion")
def medallion(root: Path) -> None:
    (root / "tools/export_lake.sh").write_text(EXPORT_LAKE)
    (root / "tools/table_facts.py").write_text(TABLE_FACTS)
    table(root / "expected/append_only.csv", "fact,value", [["append_only", "true"]])
    for landing, out, seed, start in (
            (root / "start/data/medallion/landing", root / "expected/visible", 97, date(2026, 12, 1)),
            (root / "variants/landing", root / "expected/variant", 101, date(2026, 11, 28))):
        files = _deliveries(seed, start, 4)
        days = list(files)
        _write_deliveries(files, landing)
        _write_expected(out / "day-1", _lakehouse(files, days[:1]))
        _write_expected(out / "all", _lakehouse(files, days))


@maker("lakehouse-from-airflow")
def lakehouse_from_airflow(root: Path) -> None:
    (root / "tools/export_lake.sh").write_text(EXPORT_LAKE)
    files = _deliveries(103, date(2026, 12, 1), 5)
    _write_deliveries(files, root / "start/data/billing/landing")
    _write_expected(root / "expected/visible", _lakehouse(files, list(files)))
    _write_expected(root / "expected/two-days", _lakehouse(files, list(files)[:2]))
    noisy = _deliveries(107, date(2027, 1, 10), 2, noisy=(1,))  # the second day must be stopped
    _write_deliveries(noisy, root / "variants/landing")
    before = _lakehouse(noisy, list(noisy)[:1])
    after = _lakehouse(noisy, list(noisy))
    _write_expected(root / "expected/gate", {"daily_sales": before["daily_sales"],
                                             "category_sales": before["category_sales"],
                                             "quarantine": after["quarantine"]})


def main() -> None:
    for mission in sys.argv[1:] or list(MAKERS):
        root = FIXTURES / mission
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        (root / "tools").mkdir()
        (root / "tools/export.py").write_text(EXPORT)
        if mission != "spark-kata":
            ship_stack(root)
        MAKERS[mission](root)
        print(f"{mission}: {sum(f.is_file() for f in root.rglob('*'))} files")


if __name__ == "__main__":
    main()
