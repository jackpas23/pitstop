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
    def __init__(self, path="index.html"):
        super().__init__()
        self.tags = []
        self.schema = []
        self.in_schema = False
        self.feed((SITE / path).read_text(encoding="utf-8"))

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


def test_product_identity_and_install_paths(page):
    identity = "Pitstop for Claude Code"
    (source,) = page.schema
    assert source["name"] == identity
    assert {"pitstop-queue", "jackpas23/pitstop"} <= set(source["alternateName"])
    meta = {el.get("property", el.get("name")): el.get("content") for el in page.elements("meta")}
    assert meta["og:title"] == meta["twitter:title"]
    assert meta["og:title"].startswith(identity)
    raw = (SITE / "index.html").read_text(encoding="utf-8")
    assert f"<title>{meta['og:title']}</title>" in raw
    assert "claude plugin install pitstop --marketplace jackpas23/pitstop" in raw
    assert "/pitstop:pitstop " in raw and "pitstop-queue" in raw
    assert "auto-compact" in raw and "160,000" in raw
    assert (ROOT / "README.md").read_text(encoding="utf-8").startswith(f"# {identity}")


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


@pytest.mark.parametrize("path", ["index.html", "claude-code-compact.html"])
def test_no_dead_navigation_or_third_party_scripts(path):
    page = Page(path)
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


def test_search_pages_and_text_index_are_staged_and_linked(page):
    import re

    guide = "claude-code-compact.html"
    sitemap = {node.text for node in ET.parse(SITE / "sitemap.xml").findall(".//{*}loc")}
    workflow = (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert sitemap == {URL, URL + guide}
    for file in (guide, "llms.txt"):
        assert file in [a["href"] for a in page.elements("a")]
        assert f"site/{file}" in workflow
    comparison = Page(guide)
    assert [el["href"] for el in comparison.elements("link") if el["rel"] == "canonical"] == [URL + guide]
    assert len(comparison.elements("h1")) == 1
    assert comparison.schema[0]["about"]["@id"] == page.schema[0]["@id"]
    assert comparison.schema[0]["url"] == URL + guide
    quick = (SITE / "llms.txt").read_text(encoding="utf-8")
    assert quick.startswith("# Pitstop for Claude Code\n")
    assert URL + guide in quick and "pitstop-queue" in quick
    files = re.findall(r"https://raw.githubusercontent.com/jackpas23/pitstop/main/([^)]+)", quick)
    assert {"docs/benchmark.md", "docs/install.md", "docs/alternatives.md"} <= set(files)
    assert all((ROOT / file).is_file() for file in files)
    assert "noindex" not in (SITE / guide).read_text(encoding="utf-8").lower()


def test_comparison_uses_recorded_trials_and_cites_the_method():
    guide = (SITE / "claude-code-compact.html").read_text(encoding="utf-8")
    source = (ROOT / "docs/benchmark.md").read_text(encoding="utf-8")
    assert GITHUB + "/blob/main/docs/benchmark.md#live-task-switches" in guide
    for time in ("3.97 s", "29.90 s", "3.93 s", "39.16 s"):
        assert time in source and time in guide
    assert "0.1.10" in guide and "mid-turn" in guide and "160,000" in guide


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
