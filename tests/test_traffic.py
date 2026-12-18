"""Maintainer reporting must be independent of the CLI and external services."""

import json
import subprocess
from datetime import datetime, timezone
from unittest.mock import Mock

from tools import traffic

TIME = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)


def test_private_snapshots_only_keep_counts_and_refresh_package_daily(tmp_path, monkeypatch):
    def api(path):
        if not path:
            return {"stargazers_count": 18, "forks_count": 2, "subscribers_count": 1, "private_field": "ignored"}
        if "popular" in path:
            return []
        return {"count": 0, "uniques": 0, path.split("/")[-1]: []}

    package = Mock(return_value={"last_day": 8, "last_week": 21, "last_month": 57})
    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", package)
    first = traffic.snapshot(tmp_path, TIME)
    second = traffic.snapshot(tmp_path, TIME.replace(hour=13))
    assert first["repo"] == {"stars": 18, "forks": 2, "subscribers": 1}
    assert first["views"]["uniques"] == 0
    assert first["referrers"] == []
    assert second["downloads"]["last_day"] == 8
    assert package.call_count == 1
    files = sorted(tmp_path.glob("*.json"))
    assert len(files) == 2
    assert json.loads(files[0].read_text()) == first
    assert json.loads(files[1].read_text()) == second
    traffic.snapshot(tmp_path, TIME.replace(day=18))
    assert package.call_count == 2


def test_permission_failure_and_new_package_do_not_erase_other_sources(tmp_path, monkeypatch):
    def api(path):
        if path == "traffic/clones":
            return {"count": 10, "uniques": 4, "clones": []}
        raise subprocess.CalledProcessError(1, "gh", stderr="sensitive diagnostic")

    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=OSError("no data")))
    result = traffic.snapshot(tmp_path, TIME)
    assert result["repo"] is result["views"] is result["downloads"] is None
    assert result["clones"]["uniques"] == 4
    assert "sensitive diagnostic" not in json.dumps(result)
    report = traffic.report(result)
    assert "10" in report and "unavailable" in report


def test_referrers_and_paths_preserve_their_counts(tmp_path, monkeypatch):
    def api(path):
        if path == "traffic/popular/referrers":
            return [{"referrer": "news.ycombinator.com", "count": 32, "uniques": 21}]
        if path == "traffic/popular/paths":
            return [{"path": "/owner/repo", "count": 25, "uniques": 13}]
        raise TimeoutError

    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=ValueError))
    report = traffic.report(traffic.snapshot(tmp_path, TIME))
    assert "news.ycombinator.com" in report and "32" in report
    assert "/owner/repo" in report and "13" in report


def test_a_malformed_response_does_not_hide_valid_metrics(tmp_path, monkeypatch):
    def api(path):
        if path == "traffic/views":
            return {"count": 777, "uniques": 90, "views": []}
        return {"message": "not a report"}

    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", Mock(return_value=["unexpected"]))
    sample = traffic.snapshot(tmp_path, TIME)
    assert sample["paths"] is sample["referrers"] is sample["clones"] is sample["downloads"] is None
    assert "777" in traffic.report(sample)


def test_github_search_uses_one_public_query_and_keeps_only_positions(tmp_path, monkeypatch):
    data = {f"q{i}": {"repositoryCount": 0, "nodes": []} for i in range(len(traffic.SEARCHES))}
    data["q0"] = {
        "repositoryCount": 2,
        "nodes": [{"nameWithOwner": "other/pitstop"}, {"nameWithOwner": traffic.REPO.upper()}],
    }
    data["q1"] = {
        "repositoryCount": 81,
        "nodes": [{"nameWithOwner": f"another/repo{i}"} for i in range(traffic.DEPTH)],
    }
    calls = []

    def run(args, **kwargs):
        if args[:3] != ["gh", "api", "graphql"]:
            raise TimeoutError
        calls.append(args[-1])
        assert kwargs["timeout"] and kwargs["check"] and kwargs["capture_output"]
        return Mock(stdout=json.dumps({"data": data}))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=OSError))
    result = traffic.snapshot(tmp_path, TIME)
    (query,) = calls
    for term in traffic.SEARCHES:
        assert f"{term} is:public" in query
    assert result["search"][traffic.SEARCHES[0]] == {"position": 2, "matches": 2}
    assert result["search"][traffic.SEARCHES[1]] == {"position": None, "matches": 81}
    assert result["search"][traffic.SEARCHES[2]] == {"position": None, "matches": 0}
    assert "other/pitstop" not in json.dumps(result)
    report = traffic.report(result)
    assert "#2 of 2" in report and f"outside top {traffic.DEPTH}" in report and "no matches" in report


def test_search_failure_does_not_hide_traffic(tmp_path, monkeypatch):
    def api(path):
        if path == "graphql":
            return {"data": {"q0": None}}
        if path == "traffic/views":
            return {"count": 12, "uniques": 10, "views": []}
        raise TimeoutError

    monkeypatch.setattr(traffic, "github", api)
    monkeypatch.setattr(traffic, "downloads", Mock(side_effect=TimeoutError))
    result = traffic.snapshot(tmp_path, TIME)
    assert result["search"] is None and result["views"]["count"] == 12
    assert "search unavailable" in traffic.report(result)


def test_search_recovers_from_a_gateway_timeout_with_small_queries(monkeypatch):
    import re

    calls = []

    def run(args, **kwargs):
        query = args[-1]
        calls.append(query)
        if len(calls) == 1:
            raise subprocess.CalledProcessError(1, args, stderr=b"gh: HTTP 502\n")
        indexes = re.findall(r"(q\d+): search", query)
        assert 0 < len(indexes) <= 5
        return Mock(
            stdout=json.dumps(
                {
                    "data": {
                        key: {"repositoryCount": int(key[1:]) + 1, "nodes": [{"nameWithOwner": traffic.REPO}]}
                        for key in indexes
                    }
                }
            )
        )

    monkeypatch.setattr(subprocess, "run", run)
    observed = traffic.positions(traffic.github("graphql")["data"])
    assert list(observed) == list(traffic.SEARCHES)
    assert observed[traffic.SEARCHES[-1]] == {"matches": len(traffic.SEARCHES), "position": 1}
    assert len(calls) == 1 + (len(traffic.SEARCHES) + 4) // 5


def test_search_does_not_repeat_auth_failures(monkeypatch):
    import pytest

    run = Mock(side_effect=subprocess.CalledProcessError(1, [], stderr=b"gh: HTTP 403\n"))
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        traffic.github("graphql")
    assert run.call_count == 1
