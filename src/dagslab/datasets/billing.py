"""Synthetic restaurant billing data: the common dataset of the curriculum.

    python -m dagslab.datasets.billing OUT --seed 7 --days 7 [--variant duplicates]

Same arguments, same bytes: fixtures and hidden variants are generated with it and then
committed. Everything is invented; no real business is behind any row.

Tables (primary key first):
  locations     location_id, name, city, opened_on
  products      product_id, name, category, unit_price, vat_rate, updated_at
  shifts        shift_id, location_id, business_date, name, opened_at, closed_at
  tickets       ticket_id, location_id, shift_id, business_date, opened_at, status, total, updated_at
  ticket_lines  line_id, ticket_id, line_number, product_id, quantity, unit_price, line_total
  payments      payment_id, ticket_id, method, amount, paid_at

Invariants of the clean data: a ticket's total is the sum of its lines; a paid ticket's
payments add up to its total; void tickets have no payments. Prices include VAT.

Variants, each one a problem seen in real pipelines:
  duplicates     some tickets are exported twice; the later `updated_at` is the good one
  late           some tickets of a day are delivered with the next day's file (`delivered_on`)
  price-change   half way, some products change price and `products` keeps both versions
  schema-change  `tickets` renames `total` to `total_amount` and adds `channel`
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random
from typing import Any

Row = dict[str, Any]
Tables = dict[str, list[Row]]

VARIANTS = ("clean", "duplicates", "late", "price-change", "schema-change")

LOCATIONS = [("Harbour Grill", "Las Palmas"), ("Old Town Tapas", "Telde"),
             ("Lagoon Kitchen", "La Laguna"), ("Dune Bistro", "Maspalomas"),
             ("Volcano Diner", "Arrecife"), ("Pier Nine", "Santa Cruz")]
PRODUCTS = [  # name, category, price in cents, VAT %
    ("Espresso", "drinks", 150, 7), ("Still Water", "drinks", 180, 7),
    ("Draft Beer", "drinks", 280, 7), ("House Wine", "drinks", 350, 7),
    ("Wrinkled Potatoes", "starters", 650, 7), ("Grilled Cheese", "starters", 790, 7),
    ("Garden Salad", "starters", 850, 7), ("Beef Burger", "mains", 1290, 7),
    ("Grilled Octopus", "mains", 1890, 7), ("Fish of the Day", "mains", 1750, 7),
    ("Mushroom Rice", "mains", 1390, 7), ("Honey Cake", "desserts", 590, 7),
    ("Ice Cream", "desserts", 450, 7), ("Tote Bag", "merchandise", 1200, 15)]
SHIFTS = [("lunch", 12), ("dinner", 19)]  # name, opening hour; both last 5 hours
METHODS = [("card", 0.62), ("cash", 0.28), ("voucher", 0.10)]


def _int(rng: Random, low: int, high: int) -> int:
    """Uniform integer in [low, high], from random() only: stable across Python versions."""
    return low + int(rng.random() * (high - low + 1))


def _pick(rng: Random, items: Sequence[Any]) -> Any:
    return items[_int(rng, 0, len(items) - 1)]


def _money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def _ts(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _method(rng: Random) -> str:
    x = rng.random()
    for name, weight in METHODS:
        x -= weight
        if x < 0:
            return name
    return METHODS[0][0]


def generate(seed: int = 7, start: date = date(2026, 12, 1), days: int = 7, locations: int = 3,
             tickets_per_shift: int = 6, variant: str = "clean") -> Tables:
    """All tables as lists of string-valued rows, in a stable order."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}: use one of {', '.join(VARIANTS)}")
    if not 1 <= locations <= len(LOCATIONS):
        raise ValueError(f"locations must be between 1 and {len(LOCATIONS)}")
    rng = Random(seed)
    loaded_at = datetime(start.year, start.month, start.day) - timedelta(days=30)
    out: Tables = {name: [] for name in
                   ("locations", "products", "shifts", "tickets", "ticket_lines", "payments")}
    for i, (name, city) in enumerate(LOCATIONS[:locations], 1):
        out["locations"].append({
            "location_id": f"L{i:02d}", "name": name, "city": city,
            "opened_on": (start - timedelta(days=_int(rng, 200, 2000))).isoformat()})
    prices: dict[str, int] = {}
    for i, (name, category, cents, vat) in enumerate(PRODUCTS, 1):
        prices[f"P{i:03d}"] = cents
        out["products"].append({
            "product_id": f"P{i:03d}", "name": name, "category": category,
            "unit_price": _money(cents), "vat_rate": f"0.{vat:02d}", "updated_at": _ts(loaded_at)})

    ticket_no = 0
    for day_no in range(days):
        day = start + timedelta(days=day_no)
        midnight = datetime(day.year, day.month, day.day)
        if variant == "price-change" and day_no == max(1, days // 2):
            for product in list(out["products"])[::3]:
                pid = product["product_id"]
                prices[pid] += _int(rng, 1, 5) * 10
                out["products"].append({**product, "unit_price": _money(prices[pid]),
                                        "updated_at": _ts(midnight)})
        for location in out["locations"]:
            for shift_name, hour in SHIFTS:
                opened = midnight + timedelta(hours=hour)
                shift_id = f"S{day:%Y%m%d}-{location['location_id']}-{shift_name[0].upper()}"
                out["shifts"].append({
                    "shift_id": shift_id, "location_id": location["location_id"],
                    "business_date": day.isoformat(), "name": shift_name,
                    "opened_at": _ts(opened), "closed_at": _ts(opened + timedelta(hours=5))})
                for _ in range(max(1, tickets_per_shift + _int(rng, -2, 2))):
                    ticket_no += 1
                    _ticket(rng, out, prices, f"T{ticket_no:06d}", location["location_id"],
                            shift_id, day, opened + timedelta(minutes=_int(rng, 0, 230)))
    _apply_variant(rng, out, variant, start + timedelta(days=days - 1))
    return out


def _ticket(rng: Random, out: Tables, prices: dict[str, int], ticket_id: str, location_id: str,
            shift_id: str, day: date, opened: datetime) -> None:
    total = 0
    for n in range(1, _int(rng, 1, 5) + 1):
        pid = _pick(rng, sorted(prices))
        quantity = _int(rng, 1, 3)
        total += quantity * prices[pid]
        out["ticket_lines"].append({
            "line_id": f"{ticket_id}-{n}", "ticket_id": ticket_id, "line_number": str(n),
            "product_id": pid, "quantity": str(quantity), "unit_price": _money(prices[pid]),
            "line_total": _money(quantity * prices[pid])})
    status = "void" if rng.random() < 0.08 else "paid"
    closed = opened + timedelta(minutes=_int(rng, 15, 65), seconds=_int(rng, 0, 59))
    out["tickets"].append({
        "ticket_id": ticket_id, "location_id": location_id, "shift_id": shift_id,
        "business_date": day.isoformat(), "opened_at": _ts(opened), "status": status,
        "total": _money(total), "updated_at": _ts(closed)})
    if status == "void":
        return
    parts = [total]
    if total > 3000 and rng.random() < 0.25:  # split bill
        first = _int(rng, 10, total // 100 - 10) * 100
        parts = [first, total - first]
    for n, cents in enumerate(parts, 1):
        out["payments"].append({
            "payment_id": f"{ticket_id}-PAY{n}", "ticket_id": ticket_id, "method": _method(rng),
            "amount": _money(cents), "paid_at": _ts(closed)})


def _apply_variant(rng: Random, out: Tables, variant: str, last_day: date) -> None:
    tickets = out["tickets"]
    if variant == "duplicates":
        extra = []
        for t in tickets:
            if rng.random() < 0.15:  # an earlier export, before the bill was closed
                extra.append({**t, "status": "open", "updated_at": t["opened_at"]})
        out["tickets"] = sorted(tickets + extra, key=lambda t: (t["ticket_id"], t["status"]))
    elif variant == "late":
        for t in tickets:
            day = date.fromisoformat(t["business_date"])
            late = day < last_day and rng.random() < 0.12
            t["delivered_on"] = (day + timedelta(days=int(late))).isoformat()
    elif variant == "schema-change":
        out["tickets"] = [{
            **{("total_amount" if k == "total" else k): v for k, v in t.items()},
            "channel": _pick(rng, ("dine-in", "takeaway", "delivery"))} for t in tickets]


def write_csv(rows: list[Row], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def write_jsonl(rows: list[Row], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def split_by(rows: list[Row], column: str) -> dict[str, list[Row]]:
    """Rows grouped by a column, e.g. one file per `business_date` or `delivered_on`."""
    groups: dict[str, list[Row]] = {}
    for r in rows:
        groups.setdefault(r[column], []).append(r)
    return dict(sorted(groups.items()))


def main() -> None:
    p = argparse.ArgumentParser(description="Generate the synthetic billing dataset as CSV.")
    p.add_argument("out", type=Path)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--start", type=date.fromisoformat, default=date(2026, 12, 1))
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--locations", type=int, default=3)
    p.add_argument("--tickets-per-shift", type=int, default=6)
    p.add_argument("--variant", choices=VARIANTS, default="clean")
    a = p.parse_args()
    tables = generate(a.seed, a.start, a.days, a.locations, a.tickets_per_shift, a.variant)
    for name, rows in tables.items():
        write_csv(rows, a.out / f"{name}.csv")
        print(f"{name}: {len(rows)} rows")


if __name__ == "__main__":
    main()
