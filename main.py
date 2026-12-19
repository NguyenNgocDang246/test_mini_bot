"""Daily job entrypoint: scrape -> diff -> upload delta -> log added/updated/skipped, exit 0."""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from pathlib import Path

from optibot.cleaner import filename_for, to_markdown
from optibot.config import Settings, load_settings
from optibot.logging_setup import setup_logging
from optibot.scraper import Article, iter_articles

log = logging.getLogger("main")


@dataclass(frozen=True)
class ScrapedDoc:
    article: Article
    path: Path
    markdown: str


def scrape(settings: Settings) -> list[ScrapedDoc]:
    """Fetch every published article, write <id>-<slug>.md, drop files for articles that disappeared."""
    out_dir = settings.articles_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    docs: list[ScrapedDoc] = []
    for article in iter_articles(settings.zendesk_base, settings.locale, settings.max_articles):
        md = to_markdown(article)
        path = out_dir / filename_for(article)
        path.write_text(md, encoding="utf-8")
        docs.append(ScrapedDoc(article, path, md))

    # The folder mirrors the site: remove local files of deleted/renamed articles.
    # Skipped when MAX_ARTICLES limits the run, since then we don't see the full set.
    if not settings.max_articles:
        keep = {d.path.name for d in docs}
        for stale in out_dir.glob("*.md"):
            if stale.name not in keep:
                stale.unlink()
                log.info("removed stale file %s", stale.name)

    log.info("scraped %d articles into %s", len(docs), out_dir)
    return docs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scrape-only", action="store_true", help="only write Markdown files, no upload")
    args = parser.parse_args()

    setup_logging()
    settings = load_settings()
    scrape(settings)

    if args.scrape_only:
        return 0

    raise NotImplementedError("upload/sync step not implemented yet")


if __name__ == "__main__":
    raise SystemExit(main())
