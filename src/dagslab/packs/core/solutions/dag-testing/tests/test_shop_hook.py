import pytest
import requests

from shop.hooks import ShopApiHook


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


class FakeSession:
    """Serves a fixed list of responses and records the params of each call."""

    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params or {}))
        return self.responses.pop(0)


def hook_with(session, monkeypatch):
    hook = ShopApiHook(backoff=0)
    monkeypatch.setattr(hook, "get_conn", lambda: session)
    return hook


def page(ids, cursor):
    return FakeResponse(200, {"data": [{"id": i} for i in ids], "next_cursor": cursor})


def test_follows_the_cursor(monkeypatch):
    s = FakeSession([page(["a", "b"], "2"), page(["c"], None)])
    got = hook_with(s, monkeypatch).get_orders("2026-12-01T00:00:00+00:00", "2026-12-02T00:00:00+00:00")
    assert [o["id"] for o in got] == ["a", "b", "c"]
    assert s.calls[1]["cursor"] == "2"
    assert s.calls[0]["updated_since"] == "2026-12-01T00:00:00+00:00"


def test_retries_server_errors(monkeypatch):
    s = FakeSession([FakeResponse(503, {}), page(["a"], None)])
    assert [o["id"] for o in hook_with(s, monkeypatch).get_orders("x", "y")] == ["a"]


def test_client_errors_are_not_retried(monkeypatch):
    s = FakeSession([FakeResponse(401, {}), page(["a"], None)])
    with pytest.raises(requests.HTTPError):
        hook_with(s, monkeypatch).get_orders("x", "y")
    assert len(s.calls) == 1
