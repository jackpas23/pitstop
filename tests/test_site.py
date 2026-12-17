"""Check the static page as crawlers and link previews see it, without JS."""

import json
import struct
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
URL = "https://jackpas23.github.io/pitstop/"
GITHUB = "https://github.com/jackpas23/pitstop"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.schema = []
        self.in_schema = False
        self.feed((SITE / "index.html").read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        self.tags.append((tag, data))
        self.in_schema = data.get("type") == "application/ld+json"

    def handle_data(self, data):
        if self.in_schema:
            self.schema.append(json.loads(data))

    def handle_endtag(self, tag):
        self.in_schema = False

    def elements(self, name):
        return [attrs for tag, attrs in self.tags if tag == name]


@pytest.fixture
def page():
    return Page()


def test_canonical_page_identifies_the_project(page):
    assert len(page.elements("h1")) == len(page.elements("title")) == 1
    canonical = [el["href"] for el in page.elements("link") if el["rel"] == "canonical"]
    assert canonical == [URL]
    assert ET.parse(SITE / "sitemap.xml").findtext(".//{*}loc") == URL
    (source,) = page.schema
    assert source["@type"] == "SoftwareSourceCode"
    assert source["codeRepository"] == GITHUB
    assert source["url"] == URL


def test_share_cards_reference_the_deployed_png(page):
    meta = {el.get("property", el.get("name")): el.get("content") for el in page.elements("meta")}
    assert "Claude Code" in meta["description"]
    assert meta["og:url"] == URL
    assert meta["og:image"] == meta["twitter:image"] == URL + "social-preview.png"
    assert meta["og:image:alt"] and meta["twitter:card"] == "summary_large_image"
    image = (ROOT / "assets/social-preview.png").read_bytes()
    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(image) < 1_000_000
    dimensions = int(meta["og:image:width"]), int(meta["og:image:height"])
    assert struct.unpack(">II", image[16:24]) == dimensions == (1280, 640)


def test_no_dead_navigation_or_third_party_scripts(page):
    ids = [el["id"] for _, el in page.tags if "id" in el]
    assert len(ids) == len(set(ids))
    links = [el["href"] for el in page.elements("a")]
    assert GITHUB in links and "https://pypi.org/project/pitstop-queue/" in links
    for _, el in page.tags:
        dest = el.get("src", el.get("href"))
        if not dest:
            continue
        if dest.startswith("#"):
            assert dest[1:] in ids
        elif dest.startswith(GITHUB + "/blob/main/"):
            assert (ROOT / urlsplit(dest).path.split("/blob/main/")[1]).is_file()
        elif not dest.startswith("https://"):
            assert (SITE / dest).is_file()
    for script in page.elements("script"):
        if "src" in script:
            assert (SITE / script["src"]).is_file()


def test_browser_demo_matches_the_runnable_queue(page):
    folder = ROOT / "examples" / "everyday"
    tasks = json.loads((folder / "tasks.json").read_text(encoding="utf-8"))
    rows = page.elements("li")
    assert len(rows) == len(tasks) == 6
    for row, task in zip(rows, tasks, strict=True):
        assert row["data-file"] == task["file"]
        assert (folder / task["file"]).is_file()
        assert row["data-prompt"] == task["prompt"]
        assert row["data-answer"] and row["data-answer"] not in task["prompt"]


def test_indexnow_verification_file_is_public_and_scoped_to_the_site():
    """Search engines must be able to retrieve the exact project verification value."""
    import re

    key = (SITE / "indexnow.txt").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key)
    workflow = (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert "site/indexnow.txt" in workflow
    assert f"base={URL}" in workflow
    assert "keyLocation=${base}indexnow.txt" in workflow
