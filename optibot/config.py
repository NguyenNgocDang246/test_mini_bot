"""Load settings from environment (.env): GEMINI_API_KEY, STORE_NAME, ZENDESK_BASE, MAX_ARTICLES."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    store_name: str
    zendesk_base: str
    locale: str
    max_articles: int  # 0 = no limit (scrape everything)
    articles_dir: Path


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        # API_KEY is accepted too: the brief's example is `docker run -e API_KEY=...`.
        gemini_api_key=os.getenv("GEMINI_API_KEY") or os.getenv("API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        store_name=os.getenv("STORE_NAME", "optibot-docs"),
        zendesk_base=os.getenv("ZENDESK_BASE", "https://support.optisigns.com").rstrip("/"),
        locale=os.getenv("ZENDESK_LOCALE", "en-us"),
        max_articles=int(os.getenv("MAX_ARTICLES", "0") or 0),
        articles_dir=Path(os.getenv("ARTICLES_DIR", str(ROOT / "data" / "articles"))),
    )
