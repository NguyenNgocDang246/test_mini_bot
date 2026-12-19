"""Convert article HTML to clean Markdown, slugify titles, add the Article URL header."""

from __future__ import annotations

import re
import unicodedata

from bs4 import BeautifulSoup
from markdownify import MarkdownConverter

from .scraper import Article

# Tags that never carry article content.
DROP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "form", "button", "svg"]

# Placeholder that survives markdownify untouched; swapped for <a id="..."></a> afterwards.
_ANCHOR_TOKEN = "OPTIBOTANCHOR{}END"
_ANCHOR_RE = re.compile(r"OPTIBOTANCHOR(\d+)END")


class _Converter(MarkdownConverter):
    class Options(MarkdownConverter.DefaultOptions):
        heading_style = "atx"
        bullets = "-"
        escape_underscores = False  # snake_case / URLs in text stay readable
        strip_document = "strip"

    def convert_img(self, el, text, parent_tags):
        # markdownify reduces images in "inline" contexts (table cells...) to alt text;
        # screenshots there are real content, so always keep them.
        return super().convert_img(el, text, set(parent_tags) - {"_inline"})


_converter = _Converter()


def slugify(text: str, max_len: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:max_len].rstrip("-") or "article"


def filename_for(article: Article) -> str:
    return f"{article.id}-{slugify(article.title)}.md"


def _mark_anchor_targets(soup: BeautifulSoup) -> list[str]:
    """Replace every in-page link target (<a name=X>, <h2 id=X>, ...) with a placeholder.

    Markdown has no id syntax, so without this the article's table-of-contents links
    (#X) would point nowhere. Returns the target ids, indexed by placeholder number.
    """
    targets = {a["href"][1:] for a in soup.find_all("a", href=True) if a["href"].startswith("#")}
    ids: list[str] = []

    for el in soup.find_all(lambda t: t.get("id") in targets or t.get("name") in targets):
        anchor_id = el.get("id") if el.get("id") in targets else el.get("name")
        targets.discard(anchor_id)  # one target per id
        token = _ANCHOR_TOKEN.format(len(ids))
        ids.append(anchor_id)
        if el.name == "a" and not el.get_text(strip=True):
            el.replace_with(token)  # bare <a name=X></a>
        else:
            p = soup.new_tag("p")
            p.string = token
            el.insert_before(p)  # e.g. <h2 id=X>: put the anchor on its own line above it
    return ids


def _preprocess(html: str) -> tuple[BeautifulSoup, list[str]]:
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(DROP_TAGS):
        tag.decompose()

    # Embedded videos carry meaning ("watch this video") -> keep them as plain links.
    for media in soup.find_all(["iframe", "video"]):
        source = media.find("source")
        src = media.get("src") or (source.get("src") if source else "") or ""
        if src:
            if src.startswith("//"):
                src = "https:" + src
            p = soup.new_tag("p")
            a = soup.new_tag("a", href=src)
            a.string = f"Video: {src}"
            p.append(a)
            media.replace_with(p)
        else:
            media.decompose()

    # Styling-only <span>s mean nothing in Markdown; unwrapping them lets adjacent
    # bold runs meet. Spans with an id may be link targets, so keep those.
    for span in soup.find_all("span"):
        if not span.get("id"):
            span.unwrap()
    # <strong><strong>X</strong></strong> -> one level of bold.
    for bold in soup.find_all(["strong", "b"]):
        if bold.find_parent(["strong", "b"]):
            bold.unwrap()
    # <strong>Pro Plus</strong><strong> plan</strong> -> one bold run (avoids "****").
    for bold in soup.find_all(["strong", "b"]):
        if bold.decomposed:  # already merged into a previous run
            continue
        nxt = bold.next_sibling
        while nxt is not None and getattr(nxt, "name", None) == bold.name:
            bold.extend(list(nxt.contents))
            nxt.decompose()
            nxt = bold.next_sibling

    for heading in soup.find_all(re.compile(r"^h[1-6]$")):
        # "## **Intro:**" -> "## Intro:" (headings are already emphasized).
        for bold in heading.find_all(["strong", "b"]):
            bold.unwrap()
        # Markdown headings can't hold images: move them to a paragraph right below.
        for img in reversed(heading.find_all("img")):
            p = soup.new_tag("p")
            p.append(img.extract())
            heading.insert_after(p)

    anchor_ids = _mark_anchor_targets(soup)

    # Remaining empty <a> tags (untargeted Zendesk anchors) are noise.
    for a in soup.find_all("a"):
        if not a.get_text(strip=True) and not a.find("img"):
            a.decompose()

    return soup, anchor_ids


def _tidy(md: str) -> str:
    md = md.replace("\u00a0", " ")
    md = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", md)  # zero-width chars
    md = re.sub(r"[ \t]+\n", "\n", md)          # trailing spaces
    md = re.sub(r"\n{3,}", "\n\n", md)           # collapse blank lines
    md = re.sub(r"^(#{1,6})\s*\n", "", md, flags=re.M)  # empty headings
    return md.strip() + "\n"


def to_markdown(article: Article) -> str:
    soup, anchor_ids = _preprocess(article.body)
    body = _converter.convert_soup(soup)
    body = _ANCHOR_RE.sub(lambda m: f'<a id="{anchor_ids[int(m.group(1))]}"></a>', body)
    header = (
        f"# {article.title}\n\n"
        f"Article URL: {article.html_url}\n"
        f"Last updated: {article.updated_at}\n\n"
    )
    return header + _tidy(body)
