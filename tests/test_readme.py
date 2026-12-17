"""Checks on the README, which is rendered somewhere other than where it is written.

GitHub and PyPI show the same file and resolve links differently, so a README
that looks right in the editor can be broken on half its audience. These are
the mistakes that are invisible at the point of writing.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
README = REPO / "README.md"


def test_images_use_absolute_urls_so_pypi_can_render_them() -> None:
    """A relative image is a broken image on every PyPI release page.

    PyPI renders this README on the project page and resolves a relative src
    against pypi.org, where nothing is. 0.1.4 shipped with exactly that.
    """
    relative = [
        src
        for src in re.findall(r'src="([^"]+)"', README.read_text(encoding="utf-8"))
        if not src.startswith(("http://", "https://"))
    ]
    assert not relative, "README images must be absolute URLs for PyPI:\n  " + "\n  ".join(relative)


def test_every_referenced_repository_file_exists() -> None:
    """A link to a doc that was renamed is the cheapest broken thing in a repo."""
    text = README.read_text(encoding="utf-8")
    missing = [
        target
        for target in re.findall(r"\]\(((?:docs|assets|examples)/[^)#]+)\)", text)
        if not (REPO / target).exists()
    ]
    assert not missing, "README links to files that do not exist:\n  " + "\n  ".join(missing)


def test_absolute_asset_urls_point_at_files_that_exist() -> None:
    """An absolute URL silently stops being checked by anything. Check it here."""
    text = README.read_text(encoding="utf-8")
    prefix = "https://raw.githubusercontent.com/jackpas23/pitstop/main/"
    missing = [
        url
        for url in re.findall(r'src="([^"]+)"', text)
        if url.startswith(prefix) and not (REPO / url[len(prefix) :]).exists()
    ]
    assert not missing, "README points at assets that are not in the repository:\n  " + "\n  ".join(missing)


def test_the_quickstart_is_on_the_first_screen() -> None:
    """Someone who already has the problem needs the install line, not the essay."""
    lines = README.read_text(encoding="utf-8").splitlines()
    index = next(number for number, line in enumerate(lines, 1) if line.startswith("## Quickstart"))
    assert index <= 30, f"the quickstart is at line {index}; it belongs on the first screen"


def test_the_install_command_names_the_distribution_not_the_command() -> None:
    """They differ, and getting it wrong is a failed install on the first try."""
    text = README.read_text(encoding="utf-8")
    assert "pip install pitstop-queue" in text
    assert "pip install pitstop\n" not in text


def test_no_documented_git_glob_silently_skips_files() -> None:
    """`git ls-files 'src/**/*.py'` misses every file directly in src/.

    In git's default pathspec a `*` already matches `/`, so `src/*.py` finds
    Python files at any depth while `src/**/*.py` requires at least one
    directory. The README shipped the second one, which quietly queued two of
    four files in a four-file project. Nothing errors; the queue is just short.
    """
    offenders = []
    for path in [README, *(REPO / "examples").glob("*.md"), *(REPO / "docs").glob("*.md")]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "ls-files" in line and "**/" in line:
                offenders.append(f"{path.relative_to(REPO)}:{number}: {line.strip()}")
    assert not offenders, "this glob skips files directly in the named directory:\n  " + "\n  ".join(offenders)


def test_every_github_url_names_one_owner() -> None:
    """A rename that misses a file is a broken badge or a 404 asset.

    The owner appears in CI badge URLs, the raw asset URL, the package
    metadata and a workflow comment. Moving the repository touched five files;
    missing one would have been invisible until someone clicked.
    """
    import re

    owners = set()
    for path in sorted(REPO.rglob("*")):
        if path.is_dir() or any(part in {".git", ".venv", "dist", "build"} for part in path.parts):
            continue
        if path.suffix not in {".md", ".py", ".toml", ".yml", ".yaml"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        owners.update(re.findall(r"github(?:usercontent)?\.com/([A-Za-z0-9-]+)/pitstop", text))
    assert owners == {"jackpas23"}, f"this repository is referenced under more than one owner: {sorted(owners)}"
