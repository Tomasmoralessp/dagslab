"""Operator: export the orders of an interval from the shop API to CSV."""
from __future__ import annotations

import csv
import os
from collections.abc import Sequence

from airflow.sdk import BaseOperator

from shop.hooks import ShopApiHook

FIELDS = ["id", "customer", "amount", "status", "updated_at"]


class ShopOrdersToCsvOperator(BaseOperator):
    template_fields: Sequence[str] = ("since", "before", "output_path")

    def __init__(self, *, since: str, before: str, output_path: str,
                 shop_conn_id: str = "shop_api", **kwargs) -> None:
        super().__init__(**kwargs)
        self.since = since
        self.before = before
        self.output_path = output_path
        self.shop_conn_id = shop_conn_id

    def execute(self, context) -> str:
        orders = ShopApiHook(shop_conn_id=self.shop_conn_id).get_orders(self.since, self.before)
        orders.sort(key=lambda o: o["id"])  # bug: wrong order
        os.makedirs(os.path.dirname(self.output_path), exist_ok=True)
        tmp = self.output_path + ".tmp"
        with open(tmp, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(orders)
        os.replace(tmp, self.output_path)
        self.log.info("%s orders -> %s", len(orders), self.output_path)
        return self.output_path
