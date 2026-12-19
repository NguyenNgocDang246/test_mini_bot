"""Tests for added/updated/skipped/deleted classification and the sync loop (fake store)."""

from pathlib import Path

from optibot.sync import LocalDoc, make_plan, sync
from optibot.vector_store import MAX_OVERLAP_TOKENS, MAX_TOKENS_PER_CHUNK, RemoteDoc, estimate_chunks


def local(article_id: str, text: str = "body") -> LocalDoc:
    return LocalDoc(article_id, Path(f"{article_id}.md"), text)


def remote(doc: LocalDoc | None, article_id: str = "", name: str = "", active: bool = True,
           content_hash: str | None = None) -> RemoteDoc:
    aid = doc.article_id if doc else article_id
    return RemoteDoc(
        name=name or f"docs/{aid}",
        article_id=aid,
        content_hash=content_hash if content_hash is not None else (doc.content_hash if doc else "x"),
        active=active,
    )


class FakeStore:
    def __init__(self, docs: list[RemoteDoc], fail: set[str] = frozenset(), fail_delete: bool = False):
        self.docs = docs
        self.fail = fail
        self.fail_delete = fail_delete
        self.uploaded: list[str] = []
        self.deleted: list[str] = []

    def list_documents(self):
        return list(self.docs)

    def upload(self, path, article_id, content_hash):
        if article_id in self.fail:
            raise RuntimeError("boom")
        self.uploaded.append(article_id)
        return f"docs/{article_id}-new"

    def delete(self, doc_name):
        if self.fail_delete:
            raise RuntimeError("boom")
        self.deleted.append(doc_name)


def test_plan_classifies_new_changed_unchanged_and_gone():
    new, changed, same = local("1"), local("2", "v2"), local("3")
    plan = make_plan(
        [new, changed, same],
        [remote(None, "2", content_hash="old-hash"), remote(same), remote(None, "9")],
        full_scrape=True,
    )
    assert plan.add == [new]
    assert [d for d, _ in plan.update] == [changed]
    assert plan.skip == [same]
    assert [r.article_id for r in plan.delete] == ["9"]


def test_partial_scrape_never_deletes_unseen_articles():
    plan = make_plan([local("1")], [remote(None, "9")], full_scrape=False)
    assert plan.delete == []


def test_failed_remote_copy_is_reuploaded():
    doc = local("1")
    plan = make_plan([doc], [remote(doc, active=False)], full_scrape=True)
    assert [d for d, _ in plan.update] == [doc]


def test_duplicate_copies_cleaned_up_when_one_is_current():
    doc = local("1")
    good, stray = remote(doc, name="docs/a"), remote(None, "1", name="docs/b", content_hash="old")
    plan = make_plan([doc], [good, stray], full_scrape=True)
    assert plan.skip == [doc]
    assert plan.cleanup == [stray]
    assert plan.delete == []


def test_sync_counts_and_replaces_old_copy():
    new, changed, same = local("1"), local("2", "v2"), local("3")
    store = FakeStore([remote(None, "2", content_hash="old"), remote(same), remote(None, "9")])
    result = sync([new, changed, same], store, full_scrape=True)

    assert (result.added, result.updated, result.skipped, result.deleted, result.failed) == (1, 1, 1, 1, 0)
    assert store.uploaded == ["1", "2"]
    assert set(store.deleted) == {"docs/2", "docs/9"}  # old copy of 2 replaced, 9 gone from site
    assert result.files_uploaded == 2 and result.chunks_uploaded == 2


def test_sync_keeps_old_copy_when_reupload_fails():
    changed = local("2", "v2")
    store = FakeStore([remote(None, "2", content_hash="old")], fail={"2"})
    result = sync([changed], store, full_scrape=True)

    assert (result.updated, result.failed) == (0, 1)
    assert store.deleted == []  # article stays searchable with its previous version


def test_second_run_is_all_skipped():
    docs = [local("1"), local("2")]
    store = FakeStore([remote(d) for d in docs])
    result = sync(docs, store, full_scrape=True)
    assert (result.added, result.updated, result.skipped) == (0, 0, 2)
    assert store.uploaded == [] and store.deleted == []


def test_failed_delete_is_counted_and_run_continues():
    new = local("1")
    store = FakeStore([remote(None, "9")], fail_delete=True)
    result = sync([new], store, full_scrape=True)
    assert (result.added, result.deleted, result.failed) == (1, 0, 1)


def test_estimate_chunks():
    step = MAX_TOKENS_PER_CHUNK - MAX_OVERLAP_TOKENS
    assert estimate_chunks("word " * 10) == 1
    assert estimate_chunks("word " * MAX_TOKENS_PER_CHUNK) == 1
    assert estimate_chunks("word " * (MAX_TOKENS_PER_CHUNK + 1)) == 2
    assert estimate_chunks("word " * (MAX_TOKENS_PER_CHUNK + step)) == 2
    assert estimate_chunks("word " * (MAX_TOKENS_PER_CHUNK + step + 1)) == 3
