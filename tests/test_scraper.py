"""Tests for Zendesk pagination, filtering and retries (no network)."""

import pytest
import requests

from optibot import scraper


class FakeResponse:
    def __init__(self, status: int, payload: dict | None = None, headers: dict | None = None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def _article(i: int, **kw) -> dict:
    return {"id": i, "title": f" Title {i} ", "html_url": f"https://x/{i}", "body": "<p>hi</p>",
            "updated_at": "2026-01-01T00:00:00Z", "draft": False, **kw}


@pytest.fixture
def fake_get(monkeypatch):
    """Install a queue of responses for requests.Session.get; returns the list of called URLs."""
    calls: list[str] = []
    queue: list[FakeResponse] = []

    def get(self, url, params=None, timeout=None):
        calls.append(url)
        return queue.pop(0)

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    return calls, queue


def test_follows_pagination_and_skips_drafts_and_empty(fake_get):
    calls, queue = fake_get
    queue += [
        FakeResponse(200, {"articles": [_article(1), _article(2, draft=True)], "next_page": "https://x/page2"}),
        FakeResponse(200, {"articles": [_article(3, body=""), _article(4)], "next_page": None}),
    ]
    got = list(scraper.iter_articles("https://x"))
    assert [a.id for a in got] == [1, 4]
    assert got[0].title == "Title 1"
    assert calls == ["https://x/api/v2/help_center/en-us/articles.json", "https://x/page2"]


def test_limit_stops_early(fake_get):
    _, queue = fake_get
    queue += [FakeResponse(200, {"articles": [_article(i) for i in range(5)], "next_page": "https://x/p2"})]
    assert len(list(scraper.iter_articles("https://x", limit=3))) == 3


def test_retries_on_429_then_succeeds(fake_get):
    calls, queue = fake_get
    queue += [
        FakeResponse(429, headers={"Retry-After": "1"}),
        FakeResponse(200, {"articles": [_article(1)], "next_page": None}),
    ]
    assert [a.id for a in scraper.iter_articles("https://x")] == [1]
    assert len(calls) == 2


def test_gives_up_after_retries(fake_get):
    _, queue = fake_get
    queue += [FakeResponse(503)] * 3
    with pytest.raises(requests.HTTPError):
        list(scraper.iter_articles("https://x"))
