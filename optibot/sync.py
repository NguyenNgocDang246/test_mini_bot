"""Compare scraped articles with the store (content hash) and upload only the delta."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from .vector_store import RemoteDoc, estimate_chunks

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LocalDoc:
    article_id: str
    path: Path
    markdown: str

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.markdown.encode("utf-8")).hexdigest()


class Store(Protocol):
    def list_documents(self) -> list[RemoteDoc]: ...
    def upload(self, path: Path, article_id: str, content_hash: str) -> str: ...
    def delete(self, doc_name: str) -> None: ...


@dataclass
class Plan:
    add: list[LocalDoc] = field(default_factory=list)
    update: list[tuple[LocalDoc, list[RemoteDoc]]] = field(default_factory=list)  # new doc, old copies
    skip: list[LocalDoc] = field(default_factory=list)
    delete: list[RemoteDoc] = field(default_factory=list)  # articles gone from the site
    cleanup: list[RemoteDoc] = field(default_factory=list)  # stray copies of kept articles


@dataclass
class SyncResult:
    added: int = 0
    updated: int = 0
    skipped: int = 0
    deleted: int = 0
    failed: int = 0
    files_uploaded: int = 0
    chunks_uploaded: int = 0


def make_plan(local: list[LocalDoc], remote: list[RemoteDoc], full_scrape: bool) -> Plan:
    """Decide what to do per article. The store's metadata is the only state we keep.

    full_scrape=False (MAX_ARTICLES set) means we didn't see every article, so nothing
    is deleted for being absent.
    """
    by_id: dict[str, list[RemoteDoc]] = {}
    for r in remote:
        by_id.setdefault(r.article_id, []).append(r)

    plan = Plan()
    for doc in local:
        copies = by_id.pop(doc.article_id, [])
        current = next((r for r in copies if r.active and r.content_hash == doc.content_hash), None)
        if current is None and copies:
            plan.update.append((doc, copies))  # changed, or a previous upload failed
        elif current is None:
            plan.add.append(doc)
        else:
            plan.skip.append(doc)
            plan.cleanup += [r for r in copies if r is not current]  # leftovers of an interrupted run

    if full_scrape:
        plan.delete = [r for copies in by_id.values() for r in copies]
    return plan


def sync(local: list[LocalDoc], store: Store, full_scrape: bool) -> SyncResult:
    plan = make_plan(local, store.list_documents(), full_scrape)
    log.info(
        "plan: add=%d update=%d skip=%d delete=%d cleanup=%d",
        len(plan.add), len(plan.update), len(plan.skip), len(plan.delete), len(plan.cleanup),
    )
    result = SyncResult(skipped=len(plan.skip))

    # Every API call is isolated: one failure is logged and counted, the run goes on,
    # and the next run retries it (the store metadata still reflects the old state).
    def upload(doc: LocalDoc) -> bool:
        try:
            store.upload(doc.path, doc.article_id, doc.content_hash)
        except Exception:
            log.exception("upload failed: %s", doc.path.name)
            result.failed += 1
            return False
        chunks = estimate_chunks(doc.markdown)
        result.files_uploaded += 1
        result.chunks_uploaded += chunks
        log.info("uploaded %s (~%d chunks)", doc.path.name, chunks)
        return True

    def delete(r: RemoteDoc) -> bool:
        try:
            store.delete(r.name)
        except Exception:
            log.exception("delete failed: %s", r.name)
            result.failed += 1
            return False
        return True

    for doc in plan.add:
        if upload(doc):
            result.added += 1

    for doc, old_copies in plan.update:
        # Upload first, delete after: the article never disappears from the store.
        if upload(doc):
            result.updated += 1
            for r in old_copies:
                delete(r)

    for r in plan.cleanup:
        delete(r)

    for r in plan.delete:
        if delete(r):
            result.deleted += 1
            log.info("deleted %s (article %s gone from the site)", r.name, r.article_id or "?")

    return result
