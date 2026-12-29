"""What each delivery must contain, and how to read it."""

import csv
from pathlib import Path

REQUIRED = {
    "locations": ["location_id", "name", "city"],
    "products": ["product_id", "name", "category", "unit_price", "updated_at"],
    "tickets": ["ticket_id", "location_id", "business_date", "status", "updated_at"],
    "ticket_lines": ["line_id", "ticket_id", "product_id", "quantity", "unit_price",
                     "line_total"],
    "payments": ["payment_id", "ticket_id", "method", "amount"],
}


class BrokenContract(Exception):
    """The delivery lacks something it promised."""


def read_delivery(folder: Path) -> dict[str, list[tuple]]:
    """Every table of a delivery, only with the promised columns. New columns are ignored."""
    out = {}
    for name, columns in REQUIRED.items():
        path = folder / f"{name}.csv"
        if not path.exists():
            raise BrokenContract(f"no {path.name} in {folder.name}")
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            missing = [c for c in columns if c not in (reader.fieldnames or [])]
            if missing:
                raise BrokenContract(f"{path.name} of {folder.name} lacks {missing}")
            out[name] = [tuple(row[c] for c in columns) for row in reader]
    return out
