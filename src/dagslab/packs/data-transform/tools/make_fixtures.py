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


# -- sql-scd2 --------------------------------------------------------------------------

ATTRIBUTES = ("name", "category", "unit_price", "vat_rate")


def _snapshots(products: list[Row], days: list[str]) -> dict[str, dict[str, Row]]:
    """What a daily full export of `products` would contain: the version of each day."""
    out: dict[str, dict[str, Row]] = {}
    for day in days:
        rows: dict[str, Row] = {}
        for p in products:  # versions come in chronological order
            if p["updated_at"][:10] <= day:
                rows[p["product_id"]] = {k: p[k] for k in ("product_id", *ATTRIBUTES)}
        out[day] = rows
    return out


def _history(snapshots: dict[str, dict[str, Row]]) -> list[tuple]:
    """Walk the days in order, opening and closing versions one by one."""
    done, live = [], {}
    for day, rows in snapshots.items():
        for pid in list(live):
            row, since = live[pid]
            if rows.get(pid) != row:
                done.append((pid, *(row[a] for a in ATTRIBUTES), since, day, "false"))
                del live[pid]
        for pid, row in rows.items():
            live.setdefault(pid, (dict(row), day))
    done += [(pid, *(row[a] for a in ATTRIBUTES), since, "", "true")
             for pid, (row, since) in live.items()]
    return sorted(done, key=lambda r: (r[0], r[5]))


def _scd2_files(t: Tables, snapshots: dict[str, dict[str, Row]], inputs: Path,
                expected: Path) -> None:
    day_of = {r["ticket_id"]: r["business_date"] for r in t["tickets"]}
    for day, products in snapshots.items():
        write_csv(list(products.values()), inputs / "products" / f"{day}.csv")
        lines = [{"line_id": r["line_id"], "business_date": day, "product_id": r["product_id"],
                  "quantity": r["quantity"]}
                 for r in t["ticket_lines"]
                 if day_of[r["ticket_id"]] == day and r["product_id"] in products]
        write_csv(lines, inputs / "ticket_lines" / f"{day}.csv")
        sold: dict[str, int] = defaultdict(int)
        for r in lines:
            sold[r["product_id"]] += int(r["quantity"])
        table(expected / "sales" / f"{day}.csv", "product_id,quantity,unit_price,revenue",
              [(pid, q, products[pid]["unit_price"], q * Decimal(products[pid]["unit_price"]))
               for pid, q in sorted(sold.items())])
    table(expected / "product_history.csv",
          "product_id,name,category,unit_price,vat_rate,valid_from,valid_to,is_current",
          _history(snapshots))


def sql_scd2(out: Path) -> None:
    start = date(2026, 12, 1)
    days = [(start + timedelta(days=n)).isoformat() for n in range(6)]
    t = generate(seed=13, start=start, days=6, tickets_per_shift=4, variant="price-change")
    snapshots = _snapshots(t["products"], days)
    for day in days[4:]:
        del snapshots[day]["P014"]  # discontinued
    _scd2_files(t, snapshots, out / "start/data/input/sql-scd2", out / "expected")

    # hidden: a price that goes back, a product missing for one day, a new one and a rename
    start = date(2026, 11, 10)
    days = [(start + timedelta(days=n)).isoformat() for n in range(6)]
    t = generate(seed=37, start=start, days=6, tickets_per_shift=4, variant="price-change")
    snapshots = _snapshots(t["products"], days)
    for day in days[4:]:
        snapshots[day]["P004"]["unit_price"] = snapshots[days[0]]["P004"]["unit_price"]
        snapshots[day]["P002"]["name"] = "Mineral Water"
    del snapshots[days[2]]["P009"]
    for day in days[:2]:
        del snapshots[day]["P014"]
    _scd2_files(t, snapshots, out / "variants", out / "expected/variant")


# -- kimball-star ----------------------------------------------------------------------

def _star_files(t: Tables, inputs: Path, expected: Path) -> None:
    """One folder per day: full exports of the dimensions, plus the tickets of the day."""
    tickets = {r["ticket_id"]: r for r in t["tickets"]}
    known = {r["location_id"] for r in t["locations"]}
    days = sorted({r["business_date"] for r in t["tickets"]})
    versions: dict[str, list[Row]] = defaultdict(list)
    for p in t["products"]:
        versions[p["product_id"]].append(p)

    def location(ticket_id: str) -> str:
        loc = tickets.get(ticket_id, {}).get("location_id")
        return loc if loc in known else "unknown"

    lines, payments = [], []
    sales: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    paid: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for day in days:
        folder = inputs / day
        write_csv(t["locations"], folder / "locations.csv")
        write_csv([p for p in t["products"] if p["updated_at"][:10] <= day], folder / "products.csv")
        write_csv([r for r in t["shifts"] if r["business_date"] == day], folder / "shifts.csv")
        write_csv([r for r in t["tickets"] if r["business_date"] == day], folder / "tickets.csv")
        day_lines = [r for r in t["ticket_lines"]
                     if tickets[r["ticket_id"]]["business_date"] == day]
        day_payments = [r for r in t["payments"] if r["paid_at"][:10] == day]
        write_csv(day_lines, folder / "ticket_lines.csv")
        write_csv(day_payments, folder / "payments.csv")
        for r in day_lines:
            ticket = tickets[r["ticket_id"]]
            in_force = [p for p in versions[r["product_id"]] if p["updated_at"][:10] <= day]
            pid, price = ((r["product_id"], in_force[-1]["unit_price"]) if in_force
                          else ("unknown", ""))
            lines.append((r["line_id"], day, location(r["ticket_id"]), ticket["shift_id"], pid,
                          price, ticket["status"], r["quantity"], r["line_total"]))
            if ticket["status"] == "paid":
                sales[day, location(r["ticket_id"])] += Decimal(r["line_total"])
        for r in day_payments:
            loc = location(r["ticket_id"])
            payments.append((r["payment_id"], r["ticket_id"], day, loc, r["method"], r["amount"]))
            paid[day, loc] += Decimal(r["amount"])

    table(expected / "ticket_lines.csv", "line_id,business_date,location_id,shift_id,product_id,"
                                         "catalog_price,status,quantity,line_total", sorted(lines))
    table(expected / "payments.csv", "payment_id,ticket_id,business_date,location_id,method,amount",
          sorted(payments))
    products = []
    for pid, items in sorted(versions.items()):
        for n, p in enumerate(items):
            end = items[n + 1]["updated_at"][:10] if n + 1 < len(items) else ""
            products.append((pid, p["name"], p["category"], p["unit_price"], p["updated_at"][:10],
                             end, "false" if end else "true"))
    table(expected / "products.csv",
          "product_id,name,category,unit_price,valid_from,valid_to,is_current", products)
    dates = [date.fromisoformat(d) for d in days]
    table(expected / "dates.csv", "date_key,date,year,month,day,iso_weekday,is_weekend",
          [(f"{d:%Y%m%d}", d, d.year, d.month, d.day, d.isoweekday(),
            str(d.isoweekday() >= 6).lower()) for d in dates])
    zero = Decimal("0.00")
    table(expected / "reconciliation.csv", "business_date,location_id,sales,payments,difference",
          [(*k, sales.get(k, zero), paid.get(k, zero), sales.get(k, zero) - paid.get(k, zero))
           for k in sorted({*sales, *paid})])


def kimball_star(out: Path) -> None:
    t = generate(seed=17, days=5, tickets_per_shift=4, variant="price-change")
    t["ticket_lines"][40]["product_id"] = "P099"  # not in the catalogue
    _star_files(t, out / "start/data/input/kimball-star", out / "expected")

    # hidden: more orphans: a ticket of an unknown location and a payment without a ticket
    t = generate(seed=41, start=date(2026, 11, 19), days=4, tickets_per_shift=4,
                 variant="price-change")
    t["ticket_lines"][15]["product_id"] = "P098"
    next(r for r in t["tickets"][30:] if r["status"] == "paid")["location_id"] = "L99"
    t["payments"].append({"payment_id": "T999999-PAY1", "ticket_id": "T999999", "method": "card",
                          "amount": "25.00", "paid_at": "2026-11-21T14:00:00Z"})
    _star_files(t, out / "variants", out / "expected/variant")


# -- dbt-kata --------------------------------------------------------------------------

def dbt_kata(out: Path) -> None:
    def files(t: Tables, folder: Path) -> None:
        for name in ("tickets", "ticket_lines", "products"):
            write_csv(t[name], folder / f"{name}.csv")

    def product_sales(t: Tables) -> list[tuple]:
        tickets = {r["ticket_id"]: r for r in t["tickets"]}
        products = {r["product_id"]: r for r in t["products"]}
        quantity: dict[tuple[str, str], int] = defaultdict(int)
        revenue: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for r in t["ticket_lines"]:
            ticket = tickets[r["ticket_id"]]
            if ticket["status"] == "paid":
                key = ticket["business_date"], r["product_id"]
                quantity[key] += int(r["quantity"])
                revenue[key] += Decimal(r["line_total"])
        return [(d, p, products[p]["name"], products[p]["category"], q, revenue[d, p])
                for (d, p), q in sorted(quantity.items())]

    header = "business_date,product_id,product_name,category,quantity,revenue"
    t = generate(seed=19, days=3, tickets_per_shift=4)
    files(t, out / "start/data/input")
    table(out / "expected/product_sales.csv", header, product_sales(t))

    # files that the learner's tests must reject
    tickets, lines = t["tickets"], t["ticket_lines"]
    write_csv([*tickets, tickets[4]], out / "broken/tickets_repeated.csv")
    write_csv([*lines, {**lines[0], "line_id": "T999999-1", "ticket_id": "T999999"}],
              out / "broken/ticket_lines_orphan.csv")
    write_csv([{**r, "total": "999.00"} if n == 7 else r for n, r in enumerate(tickets)],
              out / "broken/tickets_wrong_total.csv")

    t = generate(seed=43, start=date(2026, 11, 26), days=3, locations=4, tickets_per_shift=4)
    files(t, out / "variants")
    table(out / "expected/variant_product_sales.csv", header, product_sales(t))


# -- dbt-incremental-snapshots ---------------------------------------------------------

def dbt_incremental_snapshots(out: Path) -> None:
    lookback = 2

    def scenario(seed: int, start: date, inputs: Path, expected: Path) -> None:
        t = generate(seed=seed, start=start, days=6, variant="price-change")
        days = [(start + timedelta(days=n)).isoformat() for n in range(6)]
        for n, r in enumerate(t["tickets"]):  # like the `late` variant, but up to two days
            delay = {0: 1, 5: 2}.get(n % 13, 0)
            on = date.fromisoformat(r["business_date"]) + timedelta(days=delay)
            r["delivered_on"] = min(on.isoformat(), days[-1])
        by_day(t["tickets"], inputs / "tickets", "delivered_on")
        write_csv(t["products"], inputs / "products.csv")

        # simulate the runs one by one
        state: dict[tuple[str, str], tuple] = {}
        for as_of in days:
            since = (date.fromisoformat(as_of) - timedelta(days=lookback)).isoformat()
            totals: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
            for r in t["tickets"]:
                if r["status"] == "paid" and r["delivered_on"] <= as_of \
                        and since <= r["business_date"]:
                    totals[r["business_date"], r["location_id"]].append(Decimal(r["total"]))
            state.update({k: (*k, len(v), sum(v), as_of) for k, v in totals.items()})
        header = "business_date,location_id,tickets,revenue"
        rows = [state[k] for k in sorted(state)]
        table(expected / "incremental_sales.csv", header + ",loaded_as_of", rows)
        table(expected / "full_refresh_sales.csv", header, [r[:4] for r in rows])
        everything: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for r in t["tickets"]:
            if r["status"] == "paid":
                everything[r["business_date"], r["location_id"]] += Decimal(r["total"])
        assert [r[3] for r in rows] == [everything[k] for k in sorted(everything)]
        versions = sorted(t["products"], key=lambda p: (p["product_id"], p["updated_at"]))
        products = []
        for p, after in zip(versions, [*versions[1:], None]):
            end = after["updated_at"][:10] if after and after["product_id"] == p["product_id"] else ""
            products.append((p["product_id"], p["name"], p["unit_price"], p["updated_at"][:10], end))
        table(expected / "products.csv", "product_id,name,unit_price,valid_from,valid_to", products)

    scenario(47, date(2026, 12, 1), out / "start/data/landing", out / "expected")
    scenario(53, date(2026, 11, 3), out / "variants", out / "expected/variant")


MISSIONS: dict[str, Callable[[Path], None]] = {
    "duckdb-kata": duckdb_kata,
    "sql-window-dedup": sql_window_dedup,
    "sql-scd2": sql_scd2,
    "kimball-star": kimball_star,
    "dbt-kata": dbt_kata,
    "dbt-incremental-snapshots": dbt_incremental_snapshots,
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
