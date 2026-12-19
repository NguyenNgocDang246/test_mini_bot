"""Tests for HTML -> Markdown cleaning."""

import re
from pathlib import Path

import pytest

from optibot.cleaner import filename_for, slugify, to_markdown
from optibot.scraper import Article

FIXTURE = Path(__file__).parent / "fixtures" / "sample_article.html"


@pytest.fixture(scope="module")
def md() -> str:
    article = Article(
        id=123,
        title="How to Add a YouTube Video",
        html_url="https://support.optisigns.com/hc/en-us/articles/123-How-to-Add-a-YouTube-Video",
        body=FIXTURE.read_text(encoding="utf-8"),
        updated_at="2026-12-01T00:00:00Z",
    )
    return to_markdown(article)


def test_header_has_title_and_article_url(md):
    lines = md.splitlines()
    assert lines[0] == "# How to Add a YouTube Video"
    assert "Article URL: https://support.optisigns.com/hc/en-us/articles/123-How-to-Add-a-YouTube-Video" in lines
    assert "Last updated: 2026-12-01T00:00:00Z" in lines


def test_scripts_and_styles_removed(md):
    assert "trackPageView" not in md
    assert "color: red" not in md


def test_atx_headings_without_bold(md):
    assert "## What You'll Need:" in md
    assert "**What You'll Need:**" not in md


def test_code_block_fenced(md):
    assert "```\ncurl -s https://links.optisigns.com/rpi-update-sh -L | sh\n```" in md


def test_links_preserved(md):
    assert "[YouTube app](https://support.optisigns.com/hc/en-us/articles/360051014713)" in md


def test_every_in_page_link_has_a_target(md):
    targets = set(re.findall(r'<a id="([^"]+)"></a>', md))
    links = set(re.findall(r"\]\(#([^)\s]+)\)", md))
    assert links == {"WhatYoullNeed", "AddVideo", "Playlist"}
    assert links <= targets


def test_unreferenced_anchor_dropped(md):
    assert "UnusedAnchor" not in md


def test_anchor_sits_right_above_its_heading(md):
    assert '<a id="WhatYoullNeed"></a>\n\n## What You\'ll Need:' in md
    assert '<a id="AddVideo"></a>\n\n## Add the Video' in md


def test_image_in_heading_moved_below(md):
    assert "## Add the Video\n" in md
    assert "![YouTube app icon](https://support.optisigns.com/hc/article_attachments/1)" in md


def test_image_in_table_cell_kept(md):
    assert "![paste](https://support.optisigns.com/hc/article_attachments/3)" in md


def test_videos_become_links(md):
    assert "[Video: https://www.youtube.com/embed/abc123](https://www.youtube.com/embed/abc123)" in md
    assert "Video: https://support.optisigns.com/hc/article_attachments/2" in md


def test_bold_runs_merged_and_unnested(md):
    assert "**Free plan or higher**" in md
    assert "**paired screen**" in md
    assert "****" not in md


def test_no_html_or_invisible_leftovers(md):
    assert "\u200b" not in md
    assert "<iframe" not in md and "<span" not in md and "<video" not in md
    assert "\n\n\n" not in md


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("How to Use YouTube Live with OptiSigns", "how-to-use-youtube-live-with-optisigns"),
        ("Install/Update OptiSigns Player on RPi via Script", "install-update-optisigns-player-on-rpi-via-script"),
        ("Café & Menu Boards!", "cafe-menu-boards"),
        ("???", "article"),
    ],
)
def test_slugify(title, slug):
    assert slugify(title) == slug


def test_slugify_truncates():
    assert len(slugify("word " * 50)) <= 80


def test_filename_uses_id_and_slug():
    a = Article(id=42, title="Set Up a Screen", html_url="", body="", updated_at="")
    assert filename_for(a) == "42-set-up-a-screen.md"
