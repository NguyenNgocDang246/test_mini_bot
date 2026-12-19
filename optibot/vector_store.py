"""Gemini File Search store wrapper: get/create store, list/upload/delete documents."""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from pathlib import Path

from google import genai
from google.genai import errors, types

log = logging.getLogger(__name__)

# Chunking: support articles are short and organised by headings. ~400 whitespace tokens
# holds one or two sections (a step list + its screenshots), small enough that retrieval
# returns the relevant part instead of a whole article; 40 tokens of overlap keeps a step
# that straddles a boundary readable in both chunks.
MAX_TOKENS_PER_CHUNK = 400
MAX_OVERLAP_TOKENS = 40

POLL_SECONDS = 2
UPLOAD_TIMEOUT_SECONDS = 300
REQUEST_TIMEOUT_MS = 120_000  # generation with file search can take a while


@dataclass(frozen=True)
class RemoteDoc:
    name: str  # fileSearchStores/.../documents/...
    article_id: str
    content_hash: str
    active: bool


def estimate_chunks(text: str) -> int:
    """Chunks the whitespace chunker will produce (the API doesn't report the count)."""
    n = len(text.split())
    if n <= MAX_TOKENS_PER_CHUNK:
        return 1
    return 1 + math.ceil((n - MAX_TOKENS_PER_CHUNK) / (MAX_TOKENS_PER_CHUNK - MAX_OVERLAP_TOKENS))


def make_client(api_key: str) -> genai.Client:
    """Client with a per-request timeout and retries (the SDK default is neither)."""
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(
                attempts=5,  # incl. the first call; retries 408/429/5xx with backoff
                initial_delay=2.0,
                max_delay=30.0,
            ),
        ),
    )


class VectorStore:
    def __init__(self, api_key: str, display_name: str):
        self.client = make_client(api_key)
        self.name = self._get_or_create(display_name)

    def _get_or_create(self, display_name: str) -> str:
        for store in self.client.file_search_stores.list():
            if store.display_name == display_name:
                log.info("using store %s (%s)", display_name, store.name)
                return store.name
        store = self.client.file_search_stores.create(config={"display_name": display_name})
        log.info("created store %s (%s)", display_name, store.name)
        return store.name

    def list_documents(self) -> list[RemoteDoc]:
        docs = []
        pages = self.client.file_search_stores.documents.list(
            parent=self.name, config={"page_size": 20}  # API max
        )
        for d in pages:
            meta = {m.key: m.string_value for m in (d.custom_metadata or [])}
            docs.append(RemoteDoc(
                name=d.name,
                article_id=meta.get("article_id", ""),
                content_hash=meta.get("content_hash", ""),
                active=d.state == types.DocumentState.STATE_ACTIVE,
            ))
        return docs

    def upload(self, path: Path, article_id: str, content_hash: str) -> str:
        """Upload one Markdown file, wait until it's indexed, return the document name."""
        config = types.UploadToFileSearchStoreConfig(
            display_name=path.name,
            mime_type="text/markdown",
            custom_metadata=[
                types.CustomMetadata(key="article_id", string_value=article_id),
                types.CustomMetadata(key="content_hash", string_value=content_hash),
            ],
            chunking_config=types.ChunkingConfig(
                white_space_config=types.WhiteSpaceConfig(
                    max_tokens_per_chunk=MAX_TOKENS_PER_CHUNK,
                    max_overlap_tokens=MAX_OVERLAP_TOKENS,
                )
            ),
        )
        op = self.client.file_search_stores.upload_to_file_search_store(
            file_search_store_name=self.name, file=str(path), config=config
        )
        deadline = time.monotonic() + UPLOAD_TIMEOUT_SECONDS
        while not op.done:
            if time.monotonic() > deadline:
                raise TimeoutError(f"indexing {path.name} took over {UPLOAD_TIMEOUT_SECONDS}s")
            time.sleep(POLL_SECONDS)
            op = self.client.operations.get(op)
        if op.error:
            raise RuntimeError(f"indexing {path.name} failed: {op.error}")
        return op.response.document_name

    def delete(self, doc_name: str) -> None:
        try:
            self.client.file_search_stores.documents.delete(name=doc_name, config={"force": True})
        except errors.ClientError as e:
            if e.code != 404:  # already gone is fine
                raise
