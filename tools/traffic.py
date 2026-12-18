"""Save private GitHub traffic, search positions and PyPI download snapshots locally."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "jackpas23/pitstop"
STATS = "https://pypistats.org/api/packages/pitstop-queue/"
DEPTH = 20
SEARCHES = (
    "pitstop claude-code",
    "pitstop topic:claude-code-plugin",
    "claude code compact alternative in:name,description",
    "claude code auto-compact in:name,description,topics",
    "claude code task queue in:name,description",
    "claude-code topic:context-compaction",
    "claude code long-running tasks in:name,description",
    "claude code checkpoints in:name,description",
    "claude code context window in:name,description,topics",
    "pitstop claude code in:name,description,readme",
    "claude-code",
    "plugin",
    "claude-code-plugin",
    "claude code plugin",
    "topic:claude-code",
    "topic:claude-code-plugin",
    "topic:claude-code-plugins",
    "topic:claude-code-hooks",
    "topic:plugin topic:claude-code",
    "claude code plugin compact in:name,description",
)
SOURCES = {
    "repo": "",
    "views": "traffic/views",
    "clones": "traffic/clones",
    "referrers": "traffic/popular/referrers",
    "paths": "traffic/popular/paths",
    "search": "graphql",
    "release": "releases/latest",
    "release_downloads": "releases",
}


def _request(*args: str) -> dict | list:
    result = subprocess.run(["gh", "api", *args], capture_output=True, check=True, timeout=20)
    return json.loads(result.stdout)


def _search(start: int, terms: tuple[str, ...]) -> dict:
    fields = " ".join(
        f'q{i}: search(type: REPOSITORY, first: {DEPTH}, query: "{term} is:public") '
        "{ repositoryCount nodes { ... on Repository { nameWithOwner } } }"
        for i, term in enumerate(terms, start)
    )
    return _request("graphql", "-f", f"query=query {{ {fields} }}")


def github(path: str):
    if path == "releases":
        counts = Counter()
        page = 1
        while True:
            releases = _request(f"repos/{REPO}/releases?per_page=100&page={page}")
            if not isinstance(releases, list):
                raise TypeError("expected a list of releases")
            for release in releases:
                if not release["draft"]:
                    for asset in release["assets"]:
                        counts[asset["name"]] += asset["download_count"]
            if len(releases) < 100:
                return dict(counts)
            page += 1
    if path != "graphql":
        return _request(f"repos/{REPO}/{path}".rstrip("/"))
    try:
        return _search(0, SEARCHES)
    except subprocess.CalledProcessError as error:
        if not any(code in (error.stderr or b"") for code in (b"HTTP 502", b"HTTP 504")):
            raise
    except subprocess.TimeoutExpired:
        pass
    # Broad repository searches can exceed the gateway timeout in a single query.
    data = {}
    for start in range(0, len(SEARCHES), 5):
        data.update(_search(start, SEARCHES[start : start + 5])["data"])
    return {"data": data}


def positions(data: dict) -> dict:
    result = {}
    for i, term in enumerate(SEARCHES):
        page = data[f"q{i}"]
        names = [row["nameWithOwner"] for row in page["nodes"]]
        position = next((n for n, name in enumerate(names, 1) if name.lower() == REPO.lower()), None)
        result[term] = {"position": position, "matches": page["repositoryCount"]}
    return result


def _stats(endpoint: str):
    request = Request(STATS + endpoint, headers={"User-Agent": f"pitstop-maintainer (https://github.com/{REPO})"})
    with urlopen(request, timeout=12) as response:
        return json.load(response)["data"]


def _daily(day: str, counts: dict) -> dict:
    total, filtered = counts["with_mirrors"], counts["without_mirrors"]
    if type(total) is not int or type(filtered) is not int or not total >= filtered >= 0:
        raise ValueError("inconsistent PyPI counts")
    return {"date": date.fromisoformat(day).isoformat(), "with_mirrors": total, "without_mirrors": filtered}


def downloads() -> dict:
    recent = _stats("recent")
    result = {key: recent[key] for key in ("last_day", "last_week", "last_month")}
    try:
        rows = _stats("overall")
        day = max(r["date"] for r in rows)
        counts = {r["category"]: r["downloads"] for r in rows if r["date"] == day}
        result["daily"] = _daily(day, counts)
    except (OSError, ValueError, TypeError, KeyError):
        pass  # An incomplete daily breakdown must not hide the rolling counts.
    return result


def snapshot(directory: Path, now: datetime) -> dict:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    result = {"utc": now.isoformat()}
    for name, path in SOURCES.items():
        try:
            data = github(path)
            if name == "repo":
                data = {
                    "stars": data["stargazers_count"],
                    "forks": data["forks_count"],
                    "subscribers": data["subscribers_count"],
                }
            elif name in ("views", "clones"):
                data = {key: data[key] for key in ("count", "uniques", name)}
            elif name == "release":
                assets = {a["name"]: a["download_count"] for a in data["assets"]}
                data = {"tag": data["tag_name"], "assets": assets}
            elif name == "search":
                data = positions(data["data"])
            elif name in ("referrers", "paths"):
                if not isinstance(data, list):
                    raise TypeError("expected a list of traffic sources")
                field = "referrer" if name == "referrers" else "path"
                data = [{key: row[key] for key in (field, "count", "uniques")} for row in data]
            result[name] = data
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"{name} unavailable ({type(error).__name__})", file=sys.stderr)
            result[name] = None

    # PyPI Stats starts its daily refresh at 01:00 UTC. Recheck after the update,
    # even when a sample just after midnight cached the previous report.
    cutoff = now.replace(hour=1, minute=30, second=0, microsecond=0)
    if now < cutoff:
        cutoff -= timedelta(days=1)
    latest = max(directory.glob("????-??-??T*.json"), default=None)
    try:
        if latest and latest.name >= f"{cutoff:%Y-%m-%dT%H%M%S}":
            package = json.loads(latest.read_text())["downloads"]
        else:
            package = downloads()
        result["downloads"] = None
        if package is not None:
            result["downloads"] = {k: package[k] for k in ("last_day", "last_week", "last_month")}
            if isinstance(daily := package.get("daily"), dict):
                result["downloads"]["daily"] = _daily(daily["date"], daily)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"PyPI Stats unavailable ({type(error).__name__})", file=sys.stderr)
        result["downloads"] = None

    path = directory / f"{now:%Y-%m-%dT%H%M%S.%fZ}.json"
    with path.open("x", encoding="utf-8") as output:
        path.chmod(0o600)
        json.dump(result, output, indent=2)
        output.write("\n")
    return result


def report(data: dict) -> str:
    lines = [f"{REPO} · {data['utc']}"]
    repo = data["repo"]
    counts = "   ".join(f"{k} {v}" for k, v in repo.items()) if repo else "unavailable"
    lines.append(f"GitHub · {counts}")
    lines.append("GitHub traffic over the last 14 days")
    for name in ("views", "clones"):
        totals = data[name]
        counts = f"{totals['count']} total · {totals['uniques']} unique" if totals else "unavailable"
        lines.append(f"  {name:<10} {counts}")
    for name, field in (("referrers", "referrer"), ("paths", "path")):
        rows = data[name]
        lines.append(
            f"  {name} · " + ("unavailable" if rows is None else "no data" if not rows else "views / unique")
        )
        for row in rows or []:
            lines.append(f"    {row['count']} / {row['uniques']}  {row[field]!r}")
    package = data["downloads"]
    counts = (
        "   ".join(f"{period} {value}" for period, value in package.items() if period != "daily")
        if package
        else "unavailable"
    )
    lines.append(f"PyPI downloads · {counts}")
    if daily := (package or {}).get("daily"):
        lines.append(
            f"  {daily['date']} · {daily['with_mirrors']} total · {daily['without_mirrors']} excluding known mirrors"
        )
    if release := data.get("release"):
        lines.append(f"GitHub release downloads · {release['tag']}")
        lines.extend(f"  {name!r} · {count}" for name, count in release["assets"].items())
    if assets := data.get("release_downloads"):
        lines.append("Downloads across published releases")
        lines.extend(f"  {name!r} · {count}" for name, count in assets.items())
    if search := data.get("search"):
        lines.append("GitHub public repository search · default relevance")
        for term, row in search.items():
            count = row["matches"]
            if row["position"]:
                label = f"#{row['position']} of {count}"
            elif count > DEPTH:
                label = f"outside top {DEPTH} of {count}"
            else:
                label = f"absent from {count} matches" if count else "no matches"
            lines.append(f"  {term} · {label}")
    else:
        lines.append("GitHub search unavailable")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.home() / ".local/state/pitstop/traffic")
    directory = parser.parse_args().directory
    result = snapshot(directory, datetime.now(timezone.utc))
    print(report(result))
    print(f"Private snapshots in {directory}")
    if all(result[name] is None for name in SOURCES):
        raise SystemExit("GitHub unavailable. Check gh auth status and repository access.")


if __name__ == "__main__":
    main()
