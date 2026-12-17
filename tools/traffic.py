"""Save private, aggregate GitHub traffic and PyPI download snapshots locally."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "jackpas23/pitstop"
STATS = "https://pypistats.org/api/packages/pitstop-queue/recent"
SOURCES = {
    "repo": "",
    "views": "traffic/views",
    "clones": "traffic/clones",
    "referrers": "traffic/popular/referrers",
    "paths": "traffic/popular/paths",
}


def github(path: str):
    endpoint = f"repos/{REPO}/{path}".rstrip("/")
    result = subprocess.run(["gh", "api", endpoint], capture_output=True, check=True, timeout=20)
    return json.loads(result.stdout)


def downloads() -> dict:
    request = Request(STATS, headers={"User-Agent": f"pitstop-maintainer (https://github.com/{REPO})"})
    with urlopen(request, timeout=12) as response:
        return json.load(response)["data"]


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
            else:
                if not isinstance(data, list):
                    raise TypeError("expected a list of traffic sources")
                field = "referrer" if name == "referrers" else "path"
                data = [{key: row[key] for key in (field, "count", "uniques")} for row in data]
            result[name] = data
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
            print(f"{name} unavailable ({type(error).__name__})", file=sys.stderr)
            result[name] = None

    # PyPI Stats refreshes daily. Cache even a missing package until tomorrow.
    today = sorted(directory.glob(f"{now:%Y-%m-%d}T*.json"))
    try:
        package = json.loads(today[-1].read_text())["downloads"] if today else downloads()
        result["downloads"] = (
            {key: package[key] for key in ("last_day", "last_week", "last_month")} if package else None
        )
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
    counts = "   ".join(f"{period} {value}" for period, value in package.items()) if package else "unavailable"
    lines.append(f"PyPI downloads · {counts}")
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
