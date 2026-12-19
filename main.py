"""Daily job entrypoint: scrape -> diff -> upload delta -> log added/updated/skipped, exit 0."""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import asdict

from optibot.cleaner import filename_for, to_markdown
from optibot.config import ROOT, Settings, load_settings
from optibot.logging_setup import setup_logging
from optibot.scraper import iter_articles
from optibot.sync import LocalDoc, sync
from optibot.vector_store import VectorStore

log = logging.getLogger("main")

SUMMARY_PATH = ROOT / "run_summary.json"


def scrape(settings: Settings) -> list[LocalDoc]:
    """Fetch published articles, write <id>-<slug>.md, drop files for articles that disappeared."""
    out_dir = settings.articles_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    docs: list[LocalDoc] = []
    for article in iter_articles(settings.zendesk_base, settings.locale, settings.max_articles):
        md = to_markdown(article)
        path = out_dir / filename_for(article)
        path.write_text(md, encoding="utf-8", newline="\n")  # same bytes on Windows and in Docker
        docs.append(LocalDoc(str(article.id), path, md))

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
    if not args.scrape_only and not settings.gemini_api_key:
        log.error("no API key: set GEMINI_API_KEY (or API_KEY)")
        return 2

    started = time.monotonic()
    try:
        docs = scrape(settings)
        if args.scrape_only:
            return 0
        store = VectorStore(settings.gemini_api_key, settings.store_name)
        result = sync(docs, store, full_scrape=not settings.max_articles)
    except Exception:
        log.exception("run failed")
        return 1

    summary = {
        "store": store.name,
        "scraped": len(docs),
        **asdict(result),
        "seconds": round(time.monotonic() - started, 1),
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    log.info(
        "done: added=%d updated=%d skipped=%d deleted=%d failed=%d | embedded %d files, ~%d chunks",
        result.added, result.updated, result.skipped, result.deleted, result.failed,
        result.files_uploaded, result.chunks_uploaded,
    )
    return 1 if result.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
