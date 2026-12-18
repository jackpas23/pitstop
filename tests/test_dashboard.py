"""A private maintainer report with no browser requests, analytics, or write access to GitHub."""

import json
from datetime import datetime, timezone
from io import BytesIO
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


def test_package_data_refreshes_after_the_pypi_publish_window(tmp_path, monkeypatch):
    monkeypatch.setattr(traffic, "github", Mock(side_effect=TimeoutError))
    records = {"last_day": 7, "last_week": 10, "last_month": 25}
    source = Mock(side_effect=[OSError(), records])
    monkeypatch.setattr(traffic, "downloads", source)
    assert traffic.snapshot(tmp_path, NOW.replace(hour=0))["downloads"] is None
    assert traffic.snapshot(tmp_path, NOW.replace(hour=2))["downloads"] == records
    assert traffic.snapshot(tmp_path, NOW)["downloads"] == records
    assert source.call_count == 2


def test_mirror_counts_compare_matching_days_only_and_are_cached(tmp_path, monkeypatch):
    recent = {"last_day": 7, "last_week": 10, "last_month": 25}
    rows = [
        {"date": "2026-12-17", "category": "without_mirrors", "downloads": 7},
        {"date": "2026-12-16", "category": "with_mirrors", "downloads": 126},
        {"date": "2026-12-17", "category": "with_mirrors", "downloads": 20, "extra": "private"},
    ]

    def response(req, timeout):
        assert timeout
        data = rows if req.full_url.endswith("/overall") else recent
        return BytesIO(json.dumps({"data": data}).encode())

    fetch = Mock(side_effect=response)
    monkeypatch.setattr(traffic, "urlopen", fetch)
    monkeypatch.setattr(traffic, "github", Mock(side_effect=TimeoutError))
    data = traffic.snapshot(tmp_path, NOW)
    again = traffic.snapshot(tmp_path, NOW.replace(hour=22))
    assert (
        data["downloads"]
        == again["downloads"]
        == dict(recent, daily={"date": "2026-12-17", "with_mirrors": 20, "without_mirrors": 7})
    )
    assert fetch.call_count == 2
    html = dashboard.render(data, {}, [])
    assert "2026-12-17" in html and "13 known mirror" in html and "20 total" in html
    assert "private" not in json.dumps(data)


@pytest.mark.parametrize(
    "other",
    [
        None,
        [],
        [{"date": "2026-12-17", "category": "with_mirrors", "downloads": 10}],
        [
            {"date": "2026-12-16", "category": "without_mirrors", "downloads": 3},
            {"date": "2026-12-17", "category": "with_mirrors", "downloads": 10},
        ],
        [
            {"date": "2026-12-17", "category": "without_mirrors", "downloads": 11},
            {"date": "2026-12-17", "category": "with_mirrors", "downloads": 10},
        ],
    ],
)
def test_partial_mirror_feed_preserves_recent_counts(monkeypatch, other):
    recent = {"last_day": 7, "last_week": 10, "last_month": 25}

    def response(req, timeout):
        if req.full_url.endswith("/overall") and other is None:
            raise TimeoutError
        return BytesIO(json.dumps({"data": other if req.full_url.endswith("/overall") else recent}).encode())

    monkeypatch.setattr(traffic, "urlopen", response)
    assert traffic.downloads() == recent


def test_dates_and_website_referrals_distinguish_missing_from_zero():
    data = sample(18, 1)
    data["views"]["views"].append({"timestamp": "2026-12-15T00:00:00Z", "count": 26, "uniques": 14})
    html = dashboard.render(data, {}, [])
    assert "Views through 2026-12-17" in html and "Latest clone date unavailable" in html
    assert "Website referrals" in html and "No separate row" in html
    data["referrers"] = [{"referrer": "jackpas23.github.io", "count": 8, "uniques": 2}]
    html = dashboard.render(data, {}, [])
    assert (
        "8 repository views" in html and "2 unique visitors" in html and "Website page views are unmeasured" in html
    )
    data["referrers"] = None
    assert "No separate row" not in dashboard.render(data, {}, [])


def test_public_release_history_paginates_without_draft_assets(tmp_path, monkeypatch):
    def get(path, *args):
        def item(tag, count, draft=False):
            return {
                "tag_name": tag,
                "draft": draft,
                "assets": [{"name": "demo.zip", "download_count": count, "uploader": "private"}],
            }

        if path.endswith("releases?per_page=100&page=1"):
            return [item("v1", 2), item("preview", 100, True)] + [item(f"tag{x}", 0) for x in range(98)]
        if path.endswith("releases?per_page=100&page=2"):
            return [item("v0", 4)]
        raise TimeoutError

    monkeypatch.setattr(traffic, "_request", get)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=TimeoutError))
    data = traffic.snapshot(tmp_path, NOW)
    assert data["release"] is None
    assert data["release_downloads"] == {"demo.zip": 6}
    assert "private" not in json.dumps(data) and "preview" not in json.dumps(data)
    assert "6 downloads across published releases" in dashboard.render(data, {}, [])
    assert "demo.zip" in traffic.report(data)


def test_partial_cached_package_data_does_not_break_the_report(tmp_path, monkeypatch):
    broken = sample(18, 1, "18")
    broken["downloads"] = {"last_day": 7}
    write(tmp_path, broken)
    monkeypatch.setattr(traffic, "github", Mock(side_effect=TimeoutError))
    data = traffic.snapshot(tmp_path, NOW)
    assert "Unavailable" in dashboard.render(data, {}, [])
    assert data["downloads"] is None
