"""Generate the fixtures of this pack: inputs, hidden variants and expected outputs.

    python src/dagslab/packs/data-transform/tools/make_fixtures.py [mission-id ...]

Expected outputs are computed here in plain Python, never with the reference solution, so a
wrong solution cannot validate itself. Same code, same bytes.
"""

from __future__ import annotations

import csv
import shutil
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from dagslab.datasets.billing import Row, Tables, generate, write_csv

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CENT = Decimal("0.01")


def table(path: Path, header: str, rows: Iterable[Iterable[Any]]) -> None:
    """An expected CSV: a header and rows, also when there are no rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header.split(","))
        w.writerows(rows)


def by_day(rows: list[Row], folder: Path, column: str = "business_date") -> None:
    groups: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        groups[r[column]].append(r)
    for day, part in groups.items():
        write_csv(part, folder / f"{day}.csv")


# -- duckdb-kata -----------------------------------------------------------------------

def duckdb_kata(out: Path) -> None:
    def sales(t: Tables) -> list[tuple]:
        names = {r["location_id"]: r["name"] for r in t["locations"]}
        totals: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
        for r in t["tickets"]:
            if r["status"] == "paid":
                totals[r["business_date"], r["location_id"]].append(Decimal(r["total"]))
        return [(d, loc, names[loc], len(v), sum(v)) for (d, loc), v in sorted(totals.items())]

    header = "business_date,location_id,location_name,tickets,revenue"
    for folder, name, t in (
        ("start/data/input", "daily_sales", generate(seed=7, days=5)),
        ("variants", "variant_daily_sales",
         generate(seed=23, start=date(2026, 12, 3), days=4, locations=4)),
    ):
        write_csv(t["tickets"], out / folder / "tickets.csv")
        write_csv(t["locations"], out / folder / "locations.csv")
        table(out / "expected" / f"{name}.csv", header, sales(t))


# -- sql-window-dedup ------------------------------------------------------------------

def _reexport(tickets: list[Row]) -> list[Row]:
    """The `duplicates` variant plus two cases it lacks: a paid ticket voided later, and rows
    delivered twice without any change."""
    out = []
    for n, t in enumerate(tickets):
        out.append(t)
        if t["status"] == "paid" and n % 17 == 3:
            out.append({**t, "status": "void", "updated_at": t["updated_at"][:11] + "23:59:00Z"})
        elif n % 11 == 5:
            out.append(dict(t))
    return out


def _latest(tickets: list[Row]) -> list[Row]:
    best: dict[str, Row] = {}
    for t in tickets:
        if t["ticket_id"] not in best or t["updated_at"] > best[t["ticket_id"]]["updated_at"]:
            best[t["ticket_id"]] = t
    return list(best.values())


def _ticket_reports(tickets: list[Row], folder: Path) -> None:
    revenue: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    count: dict[tuple[str, str], int] = defaultdict(int)
    for t in _latest(tickets):
        if t["status"] == "paid":
            revenue[t["business_date"], t["location_id"]] += Decimal(t["total"])
            count[t["business_date"], t["location_id"]] += 1
    for day in sorted({d for d, _ in revenue}):
        yesterday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        today = {loc: v for (d, loc), v in revenue.items() if d == day}
        rows = []
        for loc, value in sorted(today.items()):
            month = sum(v for (d, x), v in revenue.items()
                        if x == loc and d[:7] == day[:7] and d <= day)
            before = revenue.get((yesterday, loc), Decimal("0.00"))
            rows.append((loc, count[day, loc], value, 1 + sum(v > value for v in today.values()),
                         month, before, value - before))
        table(folder / f"{day}.csv", "location_id,tickets,revenue,day_rank,month_revenue,"
                                     "previous_day_revenue,change", rows)


def sql_window_dedup(out: Path) -> None:
    tickets = _reexport(generate(seed=11, days=5, variant="duplicates")["tickets"])
    by_day(tickets, out / "start/data/input/sql-window-dedup/tickets")
    _ticket_reports(tickets, out / "expected")

    # hidden: a month boundary, a location closed for one day and a tie in the daily rank
    hidden = [t for t in _reexport(generate(seed=31, start=date(2026, 10, 31), days=4,
                                            variant="duplicates")["tickets"])
              if (t["business_date"], t["location_id"]) != ("2026-11-02", "L02")]
    sums: dict[str, Decimal] = defaultdict(Decimal)
    paid = [t for t in _latest(hidden) if t["status"] == "paid" and t["business_date"] == "2026-11-03"]
    for t in paid:
        sums[t["location_id"]] += Decimal(t["total"])
    ranked = sorted(sums, key=lambda loc: (-sums[loc], loc))
    lift = next(t for t in paid if t["location_id"] == ranked[1])
    total = str(Decimal(lift["total"]) + sums[ranked[0]] - sums[ranked[1]])
    for t in hidden:
        if t["ticket_id"] == lift["ticket_id"]:
            t["total"] = total
    by_day(hidden, out / "variants")
    _ticket_reports(hidden, out / "expected/variant")


MISSIONS: dict[str, Callable[[Path], None]] = {
    "duckdb-kata": duckdb_kata,
    "sql-window-dedup": sql_window_dedup,
}


def main() -> None:
    for name in sys.argv[1:] or MISSIONS:
        out = FIXTURES / name
        for sub in ("start/data", "variants", "expected"):
            shutil.rmtree(out / sub, ignore_errors=True)
        MISSIONS[name](out)
        print(name)


if __name__ == "__main__":
    main()
