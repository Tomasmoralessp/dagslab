import csv

import pytest
from billing.files import REQUIRED, BrokenContract, read_delivery


def deliver(folder, **changes):
    """A minimal delivery. `changes` replaces the columns of a table."""
    for name, columns in {**REQUIRED, **changes}.items():
        with open(folder / f"{name}.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(columns)
            w.writerow([f"{c}-1" for c in columns])


def test_reads_the_promised_columns_in_order(tmp_path):
    deliver(tmp_path, payments=["channel", *reversed(REQUIRED["payments"])])
    assert read_delivery(tmp_path)["payments"] == [
        ("payment_id-1", "ticket_id-1", "method-1", "amount-1")]


def test_a_renamed_column_breaks_the_contract(tmp_path):
    deliver(tmp_path, ticket_lines=["line_id", "ticket_id", "product_id", "qty", "unit_price",
                                    "line_total"])
    with pytest.raises(BrokenContract, match="quantity"):
        read_delivery(tmp_path)


def test_a_missing_file_breaks_the_contract(tmp_path):
    deliver(tmp_path)
    (tmp_path / "payments.csv").unlink()
    with pytest.raises(BrokenContract, match="payments"):
        read_delivery(tmp_path)
