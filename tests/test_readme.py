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


def test_images_are_relative_so_a_private_repo_still_renders_them() -> None:
    """raw.githubusercontent.com will not serve a private repository's files.

    An absolute raw URL renders on PyPI and on a public repository, and 404s
    on a private one, so the banner vanishes for exactly the people reviewing
    it before launch. A relative path renders on GitHub at every stage.

    PyPI cannot resolve a relative path, so `hatch_build.py` rewrites these
    while building the distribution. The file on disk stays relative.
    """
    import re

    absolute = [
        src
        for src in re.findall(r'<img[^>]*\ssrc="([^"]+)"', README.read_text(encoding="utf-8"))
        if src.startswith(("http://", "https://"))
    ]
    assert not absolute, "images belong relative; hatch_build.py absolutises them for PyPI:\n  " + "\n  ".join(
        absolute
    )


def test_the_build_hook_absolutises_every_image() -> None:
    """The half that only matters at build time, checked without building."""
    import sys

    sys.path.insert(0, str(REPO))
    from hatch_build import absolutise

    rewritten = absolutise(README.read_text(encoding="utf-8"))
    assert 'src="assets/demo.gif"' not in rewritten
    assert 'src="https://raw.githubusercontent.com/jackpas23/pitstop/main/assets/demo.gif"' in rewritten


def test_the_build_hook_leaves_absolute_urls_alone() -> None:
    from hatch_build import absolutise

    already = '<img src="https://example.com/a.png" width="10">'
    assert absolutise(already) == already


def test_the_build_hook_points_documentation_at_the_repository() -> None:
    """A relative doc link otherwise resolves against pypi.org."""
    from hatch_build import absolutise

    link = "See [design notes](docs/design.md) for why."
    assert (
        absolutise(link)
        == "See [design notes](https://github.com/jackpas23/pitstop/blob/main/docs/design.md) for why."
    )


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


def test_pypi_description_has_no_package_relative_links() -> None:
    """PyPI preserves relative hrefs, so a click goes to pypi.org/project/.../docs/."""
    from hatch_build import absolutise

    rendered = absolutise(README.read_text(encoding="utf-8"))
    targets = re.findall(r"\]\(([^)]+)\)", rendered)
    assert targets
    assert [t for t in targets if not t.startswith(("https://", "#"))] == []


def test_pypi_distinguishes_files_directories_and_external_links() -> None:
    from hatch_build import absolutise

    repo = "https://github.com/jackpas23/pitstop"
    markdown = (
        "[files](examples/) [how](./docs/install.md#tmux) [license](LICENSE) "
        "[website](https://example.org) [here](#quickstart) [contact](mailto:dev@example.org)"
    )
    expected = (
        f"[files]({repo}/tree/main/examples/) [how]({repo}/blob/main/docs/install.md#tmux) "
        f"[license]({repo}/blob/main/LICENSE) [website](https://example.org) "
        "[here](#quickstart) [contact](mailto:dev@example.org)"
    )
    assert absolutise(markdown) == expected
    assert absolutise(expected) == expected


def test_uninstall_names_the_same_package_as_install() -> None:
    guide = (REPO / "docs" / "install.md").read_text(encoding="utf-8")
    assert re.findall(r"pip uninstall (\S+)", guide) == ["pitstop-queue"]


def test_quickstart_exercises_the_queue_without_an_agent(tmp_path: Path) -> None:
    """Run the actual shell block. No account, hooks, repository or tmux required."""
    import os
    import subprocess
    import sys

    text = README.read_text(encoding="utf-8")
    sample = re.search(r"### Try the queue without Claude Code.*?```bash\n(.*?)```", text, re.DOTALL)
    assert sample, "missing runnable example"
    result = subprocess.run(
        ["bash", "-eu", "-c", 'pitstop() { "$PYTHON" -m pitstop "$@"; }\n' + sample[1]],
        env={
            "HOME": str(tmp_path),
            "TMPDIR": str(tmp_path),
            "PATH": os.environ["PATH"],
            "PYTHON": sys.executable,
            "PYTHONPATH": str(REPO / "src"),
        },
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    assert "task 1 of 2" in result.stdout
    assert "task 2 of 2" in result.stdout
    assert "1 settled" in result.stdout
    assert not (tmp_path / ".pitstop").exists()
    assert not list(tmp_path.rglob(".claude"))


def test_relative_markdown_images_use_raw_files_too() -> None:
    from hatch_build import absolutise

    assert absolutise("![demo](./assets/demo.gif)") == (
        "![demo](https://raw.githubusercontent.com/jackpas23/pitstop/main/assets/demo.gif)"
    )
