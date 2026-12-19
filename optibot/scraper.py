"""Fetch articles from the Zendesk Help Center API (support.optisigns.com), following pagination."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Iterator

import requests

log = logging.getLogger(__name__)

PAGE_SIZE = 100  # Zendesk max per_page


@dataclass(frozen=True)
class Article:
    id: int
    title: str
    html_url: str
    body: str
    updated_at: str


def _get(session: requests.Session, url: str, params: dict | None = None, retries: int = 3) -> dict:
    for attempt in range(1, retries + 1):
        resp = session.get(url, params=params, timeout=30)
        retryable = resp.status_code == 429 or resp.status_code >= 500
        if retryable and attempt < retries:
            wait = int(resp.headers.get("Retry-After", 2 * attempt))
            log.warning("HTTP %s on %s, retrying in %ss", resp.status_code, url, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp.json()


def iter_articles(base_url: str, locale: str = "en-us", limit: int = 0) -> Iterator[Article]:
    """Yield published articles; limit=0 means all of them."""
    session = requests.Session()
    session.headers["User-Agent"] = "optibot-mini-clone/1.0"
    url: str | None = f"{base_url}/api/v2/help_center/{locale}/articles.json"
    params: dict | None = {"per_page": PAGE_SIZE, "sort_by": "created_at", "sort_order": "asc"}
    count = 0
    while url:
        data = _get(session, url, params)
        params = None  # next_page already carries the query string
        for a in data.get("articles", []):
            if a.get("draft") or not a.get("body"):
                continue
            yield Article(
                id=a["id"],
                title=a["title"].strip(),
                html_url=a["html_url"],
                body=a["body"],
                updated_at=a["updated_at"],
            )
            count += 1
            if limit and count >= limit:
                return
        url = data.get("next_page")
