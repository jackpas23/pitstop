"""Build a local-only Pitstop discovery dashboard. Run with python3 -m tools.dashboard."""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from tools import traffic

REGISTER = Path(__file__).resolve().parents[1] / "docs" / "distribution.csv"
MISSING = "Unavailable"


def previous(directory: Path, current: dict) -> dict | None:
    """Compare to the last readable sample from an earlier UTC date, never an intraday rerun."""
    for path in sorted(directory.glob("????-??-??T*.json"), reverse=True):
        if path.name[:10] >= current["utc"][:10]:
            continue
        try:
            sample = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(sample, dict) and str(sample.get("utc"))[:10] == path.name[:10]:
                return sample
        except (OSError, ValueError):
            continue
    return None


def pull_request(repo: str, number: str) -> dict:
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/pulls/{number}"], capture_output=True, check=True, timeout=12
    )
    return json.loads(result.stdout)


def catalog(source: Path, *, refresh: bool = True) -> list[dict]:
    with source.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        if row["status"] != "open-pr" or not refresh:
            continue
        match = re.fullmatch(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/([0-9]+)", row["public_url"])
        row["status"] = MISSING
        if match:
            try:
                data = pull_request(*match.groups())
                row["status"] = "Merged" if data["merged"] else {"open": "Open", "closed": "Closed"}[data["state"]]
            except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
                continue
    return rows


def text(value) -> str:
    return escape(str(value)) if value is not None else MISSING


def table(headers, rows) -> str:
    head = "".join(f"<th>{text(label)}</th>" for label in headers)
    body = "".join("<tr>" + "".join(f"<td>{text(value)}</td>" for value in row) + "</tr>" for row in rows)
    return (
        f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>" if body else "<p>No rows reported.</p>"
    )


def rank(row):
    if not row:
        return None
    if row["position"]:
        return f"#{row['position']}"
    return f"Outside top {traffic.DEPTH}" if row["matches"] > traffic.DEPTH else "Absent"


def render(data: dict, prior: dict, channels: list[dict]) -> str:
    def summary(sample: dict) -> list:
        repo = sample.get("repo") or {}
        return [
            repo.get("stars"),
            repo.get("forks"),
            (sample.get("views") or {}).get("count"),
            (sample.get("views") or {}).get("uniques"),
            (sample.get("clones") or {}).get("count"),
            (sample.get("clones") or {}).get("uniques"),
            (sample.get("downloads") or {}).get("last_week"),
        ]

    stats = "".join(
        f"<div>{label}<strong>{text(current)}</strong>Prior {text(before)}</div>"
        for label, current, before in zip(
            (
                "Stars",
                "Forks",
                "Views · 14d",
                "Unique visitors · 14d",
                "Clones · 14d",
                "Unique cloners · 14d",
                "PyPI downloads · 7d",
            ),
            summary(data),
            summary(prior),
            strict=True,
        )
    )
    parts = [
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<meta name="referrer" content="no-referrer"><meta name="robots" content="noindex">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pitstop · Discovery</title>
<style>
body{{margin:32px auto;width:min(94%,1020px);background:#faf9f2;color:#14231f;font:16px/1.5 system-ui}}
h1,h2{{line-height:1.12;letter-spacing:-.04em}}h1{{font-size:clamp(32px,6vw,60px);margin:16px 0}}
h2{{margin:40px 0 12px}}p{{max-width:74ch}}a{{color:#006242}}article{{display:grid;gap:8px;grid-template-columns:repeat(auto-fit,minmax(155px,1fr))}}
article div{{background:#14231f;color:white;border-radius:9px;padding:14px;font-size:14px}}
strong{{display:block;color:#c5fa72;font-size:25px;margin:6px 0;overflow-wrap:anywhere}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}td,th{{padding:9px 5px;border-bottom:1px solid #cdd1c8;text-align:right;overflow-wrap:anywhere}}
th:first-child,td:first-child{{text-align:left}}th{{background:#e7efdb}}
@media(max-width:550px){{table{{font-size:13px}}td,th{{padding:7px 3px}}}}
</style></head><body><main>
<b>PRIVATE · {text(traffic.REPO)}</b><h1>Discovery</h1>
<p>Snapshot {text(data["utc"][:16].replace("T", " "))} UTC · Prior {text((prior.get("utc") or "No earlier sample")[:16])}</p>
<article>{stats}</article>
<p>Traffic and package counts use rolling windows. They can include automation and maintainer tests. Never sum overlapping windows or treat downloads as people.</p>"""
    ]
    dates = []
    for key in ("views", "clones"):
        rows = (data.get(key) or {}).get(key) or []
        day = max((row["timestamp"][:10] for row in rows), default=None)
        dates.append(f"{key.title()} through {text(day)}" if day else f"Latest {key[:-1]} date unavailable")
    parts.append(f"<p>{' · '.join(dates)} (UTC). Newer days have no report yet.</p>")
    sources = data.get("referrers")
    site = next((r for r in sources or [] if r["referrer"] == "jackpas23.github.io"), None)
    referrals = MISSING if sources is None else "No separate row in GitHub's top referrers"
    if site:
        referrals = f"{text(site['count'])} repository views · {text(site['uniques'])} unique visitors"
    parts.append(
        f"<h2>Website referrals · 14 days</h2><p>{referrals}</p><p>GitHub reports referrals from the entire jackpas23.github.io domain. Website page views are unmeasured.</p>"
    )
    package = data.get("downloads") or {}
    parts.append("<h2>PyPI downloads</h2>")
    if package:
        parts.append(table(("Day", "Week", "Month"), [[package[k] for k in ("last_day", "last_week", "last_month")]]))
        parts.append("<p>Rolling counts exclude known mirrors and can still include automated downloads.</p>")
    else:
        parts.append(MISSING)
    if daily := package.get("daily"):
        total, filtered = daily["with_mirrors"], daily["without_mirrors"]
        parts.append(
            f"<p>{text(daily['date'])} UTC · {total} total · {total - filtered} known mirror downloads · {filtered} remaining</p>"
        )
    for key in ("views", "clones"):
        sample = data.get(key)
        parts.append(f"<h2>Daily {key}</h2>")
        if sample:
            parts.append(
                table(
                    ("UTC", "Total", "Unique"),
                    ((r["timestamp"][:10], r["count"], r["uniques"]) for r in reversed(sample[key])),
                )
            )
        else:
            parts.append(MISSING)
    for key, field in (("referrers", "referrer"), ("paths", "path")):
        rows = data.get(key)
        parts.append(f"<h2>GitHub {key} · 14 days</h2>")
        parts.append(
            MISSING
            if rows is None
            else table((field.title(), "Views", "Unique"), ((r[field], r["count"], r["uniques"]) for r in rows))
        )
    release, assets = data.get("release"), data.get("release_downloads")
    parts.append("<h2>GitHub release files</h2>")
    if assets is not None:
        parts.append(
            f"<p>{sum(assets.values())} downloads across published releases. Counts include the latest release and repeat downloads.</p>"
        )
    latest = release["assets"] if release else {}
    parts.append(
        table(
            ("File", release["tag"] if release else "Latest", "All releases"),
            (
                (name, latest.get(name), (assets or {}).get(name))
                for name in sorted(latest.keys() | (assets or {}).keys())
            ),
        )
        if release or assets is not None
        else MISSING
    )
    parts.append(
        "<h2>GitHub repository search</h2><p>Default relevance among public repositories. Positions can change between searches.</p>"
    )
    search = data.get("search")
    before = prior.get("search") or {}
    parts.append(
        table(
            ("Query", "Current", "Prior", "Results"),
            ((q, rank(r), rank(before.get(q)), r["matches"]) for q, r in search.items()),
        )
        if search
        else MISSING
    )
    parts.append(
        "<h2>Distribution</h2><p>PR states come from GitHub. Other entries reflect the last manual check in the distribution register. Verify a merged contribution on the destination site.</p><ul>"
    )
    for row in channels:
        address = row["public_url"]
        channel = text(row["channel"])
        if urlsplit(address).scheme == "https":
            channel = f'<a rel="noreferrer" href="{text(address)}">{channel}</a>'
        parts.append(f"<li>{channel} · {text(row['status'])}</li>")
    return "\n".join([*parts, "</ul></main></body></html>"])


def publish(directory: Path, data: dict, channels: list[dict]) -> Path:
    html = render(data, previous(directory, data) or {}, channels)
    output = directory / "dashboard.html"
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False) as f:
        f.write(html)
    Path(f.name).replace(output)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.home() / ".local/state/pitstop/traffic")
    directory = parser.parse_args().directory
    data = traffic.snapshot(directory, datetime.now(timezone.utc))
    print(publish(directory, data, catalog(REGISTER)))
    if all(data[k] is None for k in traffic.SOURCES):
        raise SystemExit("GitHub unavailable. Check gh auth status and repository access.")


if __name__ == "__main__":
    main()
