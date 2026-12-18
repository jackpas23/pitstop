"""A private maintainer report with no browser requests, analytics, or write access to GitHub."""

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from tools import dashboard, traffic

NOW = datetime(2026, 12, 18, 21, tzinfo=timezone.utc)


def test_release_uses_only_latest_tag_and_public_download_counts(tmp_path, monkeypatch):
    def api(path):
        if path == "releases/latest":
            return {
                "tag_name": "v0.3.0",
                "draft": False,
                "assets": [{"name": "demo.mp4", "download_count": 0, "uploader": "private"}],
            }
        raise TimeoutError

    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=OSError))
    sample = traffic.snapshot(tmp_path, NOW)
    assert sample["release"] == {"tag": "v0.3.0", "assets": {"demo.mp4": 0}}
    assert "private" not in json.dumps(sample)
    assert "demo.mp4" in traffic.report(sample)
    assert sample["repo"] is None


def test_release_failure_does_not_hide_other_sources(tmp_path, monkeypatch):
    def api(path):
        if not path:
            return {"stargazers_count": 3, "forks_count": 2, "subscribers_count": 1}
        if path == "releases/latest":
            return {"tag_name": "v1", "assets": [{"unexpected": True}]}
        raise TimeoutError

    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=OSError))
    sample = traffic.snapshot(tmp_path, NOW)
    assert sample["release"] is None
    assert sample["repo"]["stars"] == 3


def sample(day, rank, hour="00"):
    return {
        "utc": f"2026-12-{day}T{hour}:00:00+00:00",
        "repo": {"stars": day, "forks": 1},
        "views": {
            "count": 103,
            "uniques": 87,
            "views": [{"timestamp": "2026-12-17T00:00:00Z", "count": 77, "uniques": 33}],
        },
        "clones": None,
        "paths": [],
        "referrers": [{"referrer": "<script>bad</script>", "count": 4, "uniques": 2}],
        "search": {"pitstop": {"position": rank, "matches": 105}, "plugin": {"position": None, "matches": 1034}},
        "downloads": {"last_day": 0, "last_week": 0, "last_month": 0},
    }


def write(directory, data):
    (directory / (data["utc"][:13] + ".json")).write_text(json.dumps(data))


def test_private_page_compares_latest_per_day_and_escapes_html(tmp_path):
    for data in [sample(15, 11), sample(16, 10), sample(16, 6, "11"), sample(18, 5), sample(18, 3, "12")]:
        write(tmp_path, data)
    (tmp_path / "2026-12-17T00.json").write_text("{")
    assert dashboard.previous(tmp_path, sample(18, 3, "12"))["search"]["pitstop"]["position"] == 6
    out = dashboard.publish(tmp_path, sample(18, 3, "12"), [])
    assert out.stat().st_mode & 0o777 == 0o600
    html = out.read_text()
    assert "2026-12-16" in html and "#3" in html and "#6" in html
    assert "2026-12-17" in html and "77" in html and "33" in html
    assert "Outside top 20" in html and "Unavailable" in html
    assert "&lt;script&gt;" in html and "<script" not in html and "src=" not in html
    assert "default-src 'none'" in html
    assert "PyPI" in html and "GitHub" in html


def test_first_sample_partial_failure_and_different_queries(tmp_path):
    first = sample(17, 1)
    assert dashboard.previous(tmp_path, first) is None
    first["search"] = None
    write(tmp_path, first)
    today = sample(18, 2)
    today["release"] = {"tag": "v0.3.0", "assets": {"<demo>.mp4": 2}}
    today["downloads"] = None
    html = dashboard.publish(tmp_path, today, []).read_text()
    assert "#2" in html and "v0.3.0" in html and "&lt;demo&gt;.mp4" in html
    assert "Unavailable" in html
    empty = dict.fromkeys(traffic.SOURCES)
    empty.update(utc=first["utc"], downloads=None)
    assert "Unavailable" in dashboard.publish(tmp_path, empty, []).read_text()


@pytest.mark.parametrize(
    ("merged", "state", "expected"),
    [(True, "closed", "Merged"), (False, "open", "Open"), (False, "closed", "Closed")],
)
def test_catalog_checks_read_only_public_github_pull_requests(tmp_path, monkeypatch, merged, state, expected):
    rows = tmp_path / "links.csv"
    rows.write_text(
        "channel,status,public_url\nA,open-pr,https://github.com/org/repo/pull/10\nB,open-pr,https://example.org/org/repo/pull/10\nC,owned,javascript:alert(1)\n"
    )
    call = Mock(return_value={"merged": merged, "state": state})
    monkeypatch.setattr(dashboard, "pull_request", call)
    status = dashboard.catalog(rows)
    call.assert_called_once_with("org/repo", "10")
    html = dashboard.publish(tmp_path, sample(18, 1), status).read_text()
    assert expected in html and "javascript:" not in html
    call.side_effect = TimeoutError
    assert "Unavailable" in dashboard.publish(tmp_path, sample(18, 1), dashboard.catalog(rows)).read_text()


def test_public_register_contains_no_private_or_duplicate_links():
    source = Path(__file__).resolve().parents[1] / "docs/distribution.csv"
    rows = dashboard.catalog(source, refresh=False)
    assert len(rows) >= 27
    assert len({row["public_url"] for row in rows}) == len(rows)
    assert all(
        (row["public_url"].startswith("https://") and "?" not in row["public_url"])
        or row["public_url"].startswith("https://techtools.cz/tools/launchpad/?tool=")
        for row in rows
    )
