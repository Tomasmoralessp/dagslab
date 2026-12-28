"""Data files of the four incidents, from the synthetic billing dataset.

    python src/dagslab/packs/core/tools/make_incident_fixtures.py

Same code, same bytes. It also prints the values the missions expect, computed here with
plain Python and integer cents: they never come from the reference solutions.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path

from dagslab.datasets.billing import Row, generate, split_by, write_csv

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PAYMENT_COLUMNS = ["payment_id", "ticket_id", "method", "amount", "paid_at"]


def cents(money: str) -> int:
    units, decimals = money.split(".")
    return int(units) * 100 + int(decimals)


def money(value: int) -> str:
    return f"{value // 100}.{value % 100:02d}"


def pick(row: Row, columns: list[str]) -> Row:
    return {c: row[c] for c in columns}


def literal(value: str | None) -> str:
    return "null" if value is None else "'" + value.replace("'", "''") + "'"


def insert_sql(table: str, rows: list[Row]) -> str:
    values = ",\n".join("  (" + ", ".join(literal(v) for v in r.values()) + ")" for r in rows)
    return f"insert into {table} ({', '.join(rows[0])}) values\n{values};\n"


def renumber(rows: Iterable[Row], prefix: str) -> list[Row]:
    """Other ticket ids, so that a hidden day never collides with the learner's days."""
    return [{k: v.replace("T0", prefix, 1) if k in ("ticket_id", "payment_id") else v
             for k, v in r.items()} for r in rows]


def totals(rows: list[Row], keys: list[str], amount: str) -> list[Row]:
    """Count and sum by key, sorted: [{**keys, "count": n, "sum": cents}]"""
    groups: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(cents(r[amount]))
    return [{**dict(zip(keys, k, strict=True)), "count": len(v), "sum": sum(v)}
            for k, v in sorted(groups.items())]


def show(title: str, rows: list[Row], keys: list[str]) -> None:
    print(f"{title}:\n  " + ";".join(
        ",".join([*(r[k] for k in keys), str(r["count"]), money(r["sum"])]) for r in rows))


# -- broken-connection ----------------------------------------------------------------

def payments_with_day(seed: int, start: date, days: int) -> list[Row]:
    tables = generate(seed=seed, start=start, days=days)
    day_of = {t["ticket_id"]: t["business_date"] for t in tables["tickets"]}
    return [{**p, "business_date": day_of[p["ticket_id"]]} for p in tables["payments"]]


def broken_connection() -> None:
    root = FIXTURES / "broken-connection"
    payments = payments_with_day(seed=21, start=date(2026, 12, 1), days=7)
    for day, rows in split_by(payments, "business_date").items():
        write_csv([pick(r, PAYMENT_COLUMNS) for r in rows],
                  root / f"start/data/landing/payments/{day}.csv")
    loaded = [r for r in payments if r["business_date"] <= "2026-12-04"]
    mart = [{"business_date": r["business_date"], "method": r["method"],
             "payments": str(r["count"]), "amount": money(r["sum"])}
            for r in totals(loaded, ["business_date", "method"], "amount")]
    (root / "start/warehouse/init/02_history.sql").write_text(
        "-- Days already loaded when the warehouse moved to its new server.\n"
        + insert_sql("staging.payments", loaded) + insert_sql("mart.daily_payments", mart))
    show("broken-connection, mart by day", totals(payments, ["business_date"], "amount"),
         ["business_date"])

    hidden = renumber(payments_with_day(seed=43, start=date(2026, 12, 8), days=1), "T9")
    write_csv([pick(r, PAYMENT_COLUMNS) for r in hidden], root / "variants/2026-12-08.csv")
    show("broken-connection, hidden day", totals(hidden, ["method"], "amount"), ["method"])


# -- stuck-sensor -----------------------------------------------------------------------

SETTLEMENT_COLUMNS = ["ticket_id", "location_id", "status", "total", "updated_at"]


def stuck_sensor() -> None:
    root = FIXTURES / "stuck-sensor"
    tickets = generate(seed=22, start=date(2026, 12, 1), days=7)["tickets"]
    for day, rows in split_by(tickets, "business_date").items():
        write_csv([pick(r, SETTLEMENT_COLUMNS) for r in rows],
                  root / f"start/pos-outbox/{day}/tickets.csv")
        (root / f"start/pos-outbox/{day}/_SUCCESS").write_text(f"{len(rows)}\n")
    paid = [r for r in tickets if r["status"] == "paid"]
    mart = [{"business_date": r["business_date"], "location_id": r["location_id"],
             "tickets": str(r["count"]), "revenue": money(r["sum"])}
            for r in totals(paid, ["business_date", "location_id"], "total")
            if r["business_date"] <= "2026-12-04"]
    history = [{**pick(r, SETTLEMENT_COLUMNS), "business_date": r["business_date"]}
               for r in tickets if r["business_date"] <= "2026-12-04"]
    (root / "start/warehouse/init/02_history.sql").write_text(
        "-- Settlements loaded before December 5.\n"
        + insert_sql("staging.tickets", history) + insert_sql("mart.daily_settlement", mart))
    show("stuck-sensor, mart by day", totals(paid, ["business_date"], "total"), ["business_date"])


# -- backfill-duplicates ------------------------------------------------------------------

TICKET_COLUMNS = ["ticket_id", "location_id", "status", "total", "updated_at"]


def first_export(tickets: list[Row]) -> list[Row]:
    """What the POS sent before correcting it: every fifth ticket was exported too early,
    with a line missing (lower total) and an older `updated_at`."""
    out = []
    for n, t in enumerate(tickets):
        if n % 5 == 2:
            t = {**t, "total": money(cents(t["total"]) * 3 // 5), "updated_at": t["opened_at"]}
        out.append(t)
    return out


def backfill_duplicates() -> None:
    root = FIXTURES / "backfill-duplicates"
    resent = ("2026-12-03", "2026-12-04", "2026-12-05")
    days = split_by(generate(seed=23, start=date(2026, 12, 1), days=7)["tickets"], "business_date")
    manual = [{"ticket_id": f"M{n:04d}", "location_id": location, "business_date": day,
               "status": "paid", "total": total, "updated_at": f"{day}T22:{n * 7:02d}:00Z"}
              for n, (day, location, total) in enumerate([
                  ("2026-12-02", "L01", "23.40"), ("2026-12-02", "L01", "61.05"),
                  ("2026-12-04", "L03", "18.90"), ("2026-12-04", "L03", "47.25"),
                  ("2026-12-04", "L03", "33.10"), ("2026-12-04", "L03", "90.00")], 1)]
    history, final = [], []
    for day, rows in days.items():
        if day >= "2026-12-03":  # the landing area only keeps the last five days
            write_csv([pick(r, TICKET_COLUMNS) for r in rows],
                      root / f"start/data/landing/tickets/{day}.csv")
        typed = [m for m in manual if m["business_date"] == day]
        final += rows + typed
        night = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        history += [{**pick(r, [*TICKET_COLUMNS, "business_date"]),
                     "source": "manual" if r["ticket_id"].startswith("M") else "pos",
                     "loaded_at": f"{night}T{'09:15' if r['ticket_id'].startswith('M') else '00:05'}:00Z"}
                    for r in (first_export(rows) if day in resent else rows) + typed]

    def paid(rows: list[Row]) -> list[Row]:
        return [r for r in rows if r["status"] == "paid"]

    mart = [{"business_date": r["business_date"], "location_id": r["location_id"],
             "tickets": str(r["count"]), "revenue": money(r["sum"])}
            for r in totals(paid(history), ["business_date", "location_id"], "total")]
    (root / "start/warehouse/init/02_history.sql").write_text(
        "-- First week of December, as it was before anybody touched it.\n"
        + insert_sql("staging.tickets", history) + insert_sql("mart.daily_revenue", mart))
    show("backfill-duplicates, history by day", totals(paid(history), ["business_date"], "total"),
         ["business_date"])
    show("backfill-duplicates, mart by day", totals(paid(final), ["business_date"], "total"),
         ["business_date"])
    show("backfill-duplicates, staging by day", totals(final, ["business_date"], "total"),
         ["business_date"])

    hidden = renumber(generate(seed=47, start=date(2026, 12, 8), days=1)["tickets"], "T9")
    write_csv([pick(r, TICKET_COLUMNS) for r in first_export(hidden)],
              root / "variants/2026-12-08-first.csv")
    write_csv([pick(r, TICKET_COLUMNS) for r in hidden], root / "variants/2026-12-08-resent.csv")
    show("backfill-duplicates, hidden day in the mart", totals(paid(hidden), ["location_id"], "total"),
         ["location_id"])
    show("backfill-duplicates, hidden day in staging", totals(hidden, ["business_date"], "total"),
         ["business_date"])


# -- upstream-schema-change -----------------------------------------------------------------

V1_COLUMNS = ["ticket_id", "location_id", "business_date", "status", "total", "updated_at"]
V2_COLUMNS = ["ticket_id", "location_id", "business_date", "status", "total_amount", "updated_at",
              "channel"]


def upstream_schema_change() -> None:
    root = FIXTURES / "upstream-schema-change"

    def both(seed: int, start: date, days: int) -> tuple[dict[str, list[Row]], dict[str, list[Row]]]:
        old = generate(seed=seed, start=start, days=days)["tickets"]
        new = generate(seed=seed, start=start, days=days, variant="schema-change")["tickets"]
        return split_by(old, "business_date"), split_by(new, "business_date")

    v1, v2 = both(seed=24, start=date(2026, 12, 1), days=7)
    for day in v1:
        rows, columns = (v2[day], V2_COLUMNS) if day >= "2026-12-05" else (v1[day], V1_COLUMNS)
        write_csv([pick(r, columns) for r in rows], root / f"start/data/landing/tickets/{day}.csv")
    paid = [r for rows in v1.values() for r in rows if r["status"] == "paid"]
    show("upstream-schema-change, mart by day", totals(paid, ["business_date"], "total"),
         ["business_date"])
    changed = [r for day, rows in v2.items() if day >= "2026-12-05" for r in rows]
    show("upstream-schema-change, channels", totals(changed, ["channel"], "total_amount"), ["channel"])

    v1, v2 = both(seed=53, start=date(2026, 12, 8), days=2)
    old = renumber(v1["2026-12-08"], "T9")
    new = renumber(v2["2026-12-09"], "T9")
    write_csv([pick(r, V1_COLUMNS) for r in old], root / "variants/2026-12-08.csv")
    write_csv([pick(r, V2_COLUMNS) for r in new], root / "variants/2026-12-09.csv")
    show("upstream-schema-change, hidden old file",
         totals([r for r in old if r["status"] == "paid"], ["location_id"], "total"), ["location_id"])
    show("upstream-schema-change, hidden new file",
         totals([r for r in new if r["status"] == "paid"], ["location_id"], "total_amount"),
         ["location_id"])
    show("upstream-schema-change, hidden channels", totals(new, ["channel"], "total_amount"),
         ["channel"])


INCIDENTS: list[Callable[[], None]] = [
    broken_connection, stuck_sensor, backfill_duplicates, upstream_schema_change]

if __name__ == "__main__":
    for incident in INCIDENTS:
        incident()
