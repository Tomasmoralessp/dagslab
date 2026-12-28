from collections import defaultdict
from decimal import Decimal

import pytest

from dagslab.datasets.billing import VARIANTS, generate


@pytest.mark.parametrize("variant", VARIANTS)
def test_same_seed_same_data(variant):
    assert generate(seed=3, variant=variant) == generate(seed=3, variant=variant)
    assert generate(seed=3, variant=variant) != generate(seed=4, variant=variant)


@pytest.mark.parametrize("variant", ["clean", "price-change"])
def test_money_adds_up(variant):
    data = generate(variant=variant)
    lines, paid = defaultdict(Decimal), defaultdict(Decimal)
    for r in data["ticket_lines"]:
        assert Decimal(r["line_total"]) == int(r["quantity"]) * Decimal(r["unit_price"])
        lines[r["ticket_id"]] += Decimal(r["line_total"])
    for r in data["payments"]:
        assert Decimal(r["amount"]) > 0
        paid[r["ticket_id"]] += Decimal(r["amount"])
    for t in data["tickets"]:
        assert Decimal(t["total"]) == lines[t["ticket_id"]]
        assert paid[t["ticket_id"]] == (Decimal(t["total"]) if t["status"] == "paid" else 0)


def test_variants_have_their_problem():
    dup = generate(variant="duplicates")["tickets"]
    assert len(dup) > len({t["ticket_id"] for t in dup})
    assert any(t["delivered_on"] > t["business_date"] for t in generate(variant="late")["tickets"])
    products = generate(variant="price-change")["products"]
    assert len(products) > len({p["product_id"] for p in products})
    changed = generate(variant="schema-change")["tickets"][0]
    assert "total" not in changed and {"total_amount", "channel"} <= set(changed)
