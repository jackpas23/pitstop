"""Exercise the repository's ignore rules using Git's staging behavior."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("git"), reason="git is required to check staging")
def test_staging_keeps_maintainer_files_out_and_includes_project_assets(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", "-c", "core.excludesFile=/dev/null", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout

    private = [
        "tools/traffic.py",
        "tools/dashboard.py",
        "tests/test_dashboard.py",
        "tests/test_traffic.py",
        "docs/distribution.csv",
        "dashboard.html",
        "exports/dashboard.html",
        "tracker.csv",
        "traffic/2026-12-17T120000.000000Z.json",
        "2026-12-17T120000.000000Z.json",
        "listings/receipt.json",
        ".pitstop-maintainer/notes.md",
        "pitstop-traffic.timer",
        "pitstop-traffic.service",
    ]
    public = ["site/index.html", "examples/everyday/expenses.csv", "tools/build.py", "tests/test_workflows.py"]
    git("init", "-q")
    shutil.copyfile(Path(__file__).resolve().parents[1] / ".gitignore", tmp_path / ".gitignore")
    for path in private + public:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture")
    git("add", "--all")
    assert set(git("ls-files").splitlines()) == {".gitignore", *public}
    git("add", "--force", private[0])
    assert git("ls-files", "--cached", "--ignored", "--exclude-per-directory=.gitignore").splitlines() == [private[0]]
