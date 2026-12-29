import csv

from shop.hooks import ShopApiHook
from shop.operators import ShopOrdersToCsvOperator

ORDERS = [
    {"id": "B", "customer": "ana", "amount": "1.00", "status": "paid", "updated_at": "2026-12-01T10:00:00Z"},
    {"id": "A", "customer": "bob", "amount": "2.00", "status": "paid", "updated_at": "2026-12-01T10:00:00Z"},
    {"id": "C", "customer": "eva", "amount": "3.00", "status": "paid", "updated_at": "2026-12-01T09:00:00Z"},
]


def test_writes_sorted_csv(tmp_path, monkeypatch):
    seen = {}

    def fake_get_orders(self, since, before):
        seen.update(since=since, before=before)
        return list(ORDERS)

    monkeypatch.setattr(ShopApiHook, "get_orders", fake_get_orders)
    out = tmp_path / "x" / "orders.csv"
    op = ShopOrdersToCsvOperator(task_id="t", since="S", before="E", output_path=str(out))
    assert op.execute({}) == str(out)
    with open(out, newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["id"] for r in rows] == ["C", "A", "B"]
    assert list(rows[0]) == ["id", "customer", "amount", "status", "updated_at"]
    assert seen == {"since": "S", "before": "E"}


def test_interval_fields_are_templated():
    assert {"since", "before", "output_path"} <= set(ShopOrdersToCsvOperator.template_fields)
