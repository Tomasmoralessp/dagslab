"""Mock shop API for dagslab (given, you don't edit it).

GET /health                          -> {"status": "ok"}
GET /v1/orders?updated_since=&updated_before=&cursor=&limit=
    Authorization: Bearer <SHOP_API_TOKEN>        (401 without it)
    orders with updated_since <= updated_at < updated_before (ISO 8601, UTC),
    sorted by (updated_at, id), at most `limit` (max 10) per page:
    {"data": [...], "next_cursor": "<opaque>" | null}
Every 4th request to /v1/orders answers 503: a real API fails sometimes.
Data is read from /data/orders.json on every request.
"""
import itertools
import json
import os
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKEN = os.environ["SHOP_API_TOKEN"]
DATA = os.environ.get("SHOP_API_DATA", "/data/orders.json")
COUNTER = itertools.count(1)


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        if url.path == "/health":
            return self._send(200, {"status": "ok"})
        if url.path != "/v1/orders":
            return self._send(404, {"error": "not found"})
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self._send(401, {"error": "invalid or missing token"})
        if next(COUNTER) % 4 == 0:
            return self._send(503, {"error": "temporarily unavailable, retry"})
        qs = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            since = parse_ts(qs["updated_since"])
            before = parse_ts(qs["updated_before"])
            offset = int(qs.get("cursor") or 0)
            limit = min(int(qs.get("limit") or 10), 10)
        except (KeyError, ValueError) as e:
            return self._send(400, {"error": f"bad parameters: {e}"})
        with open(DATA) as f:
            orders = json.load(f)
        rows = sorted((o for o in orders if since <= parse_ts(o["updated_at"]) < before),
                      key=lambda o: (o["updated_at"], o["id"]))
        page = rows[offset:offset + limit]
        nxt = str(offset + limit) if offset + limit < len(rows) else None
        return self._send(200, {"data": page, "next_cursor": nxt})

    def log_message(self, fmt: str, *args) -> None:
        print(f"{self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
