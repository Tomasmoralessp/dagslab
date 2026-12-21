"""Hook for the shop API: auth from the connection, pagination and retries."""
from __future__ import annotations

import time
from typing import Any

import requests
from airflow.sdk import BaseHook


class ShopApiHook(BaseHook):
    conn_name_attr = "shop_conn_id"
    default_conn_name = "shop_api"
    conn_type = "http"
    hook_name = "Shop API"

    def __init__(self, shop_conn_id: str = default_conn_name, retries: int = 3,
                 backoff: float = 0.5) -> None:
        super().__init__()
        self.shop_conn_id = shop_conn_id
        self.retries = retries
        self.backoff = backoff
        self._session: requests.Session | None = None
        self.base_url = ""

    def get_conn(self) -> requests.Session:
        if self._session is None:
            conn = self.get_connection(self.shop_conn_id)
            schema = conn.schema or "http"
            port = f":{conn.port}" if conn.port else ""
            self.base_url = f"{schema}://{conn.host}{port}"
            self._session = requests.Session()
            self._session.headers["Authorization"] = f"Bearer {conn.password}"
        return self._session

    def _get(self, path: str, params: dict[str, Any]) -> dict:
        session = self.get_conn()
        for attempt in range(1, self.retries + 1):
            resp = session.get(f"{self.base_url}{path}", params=params, timeout=30)
            if resp.status_code < 500 or attempt == self.retries:
                resp.raise_for_status()
                return resp.json()
            self.log.warning("shop API %s, retry %s/%s", resp.status_code, attempt, self.retries)
            time.sleep(self.backoff * attempt)
        raise RuntimeError("unreachable")

    def get_orders(self, since: str, before: str) -> list[dict]:
        """All orders with since <= updated_at < before, following the cursor."""
        orders: list[dict] = []
        cursor = None
        while True:
            params = {"updated_since": since, "updated_before": before, "limit": 10}
            if cursor:
                params["cursor"] = cursor
            page = self._get("/v1/orders", params)
            orders.extend(page["data"])
            cursor = page.get("next_cursor")
            if not cursor:
                return orders
