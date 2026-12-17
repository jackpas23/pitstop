"""Create a self-contained example without binding a pane or editing the current project."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from . import install, queue, state

SAMPLES = Path(__file__).with_name("everyday")
if not SAMPLES.is_dir() and Path(__file__).resolve().parents[1].name == "src":
    SAMPLES = Path(__file__).resolve().parents[2] / "examples" / "everyday"

BRIEFING = (
    "Read the file in the task data. Leave it unchanged. Save your answer as a one-line note. Never send messages."
)


def create(root: Path, tasks: list[dict]) -> Path:
    target = root / "pitstop-demo"
    if target.exists() or target.is_symlink():
        raise RuntimeError(f"{target} already exists. Pick a different parent directory with --root.")
    # Publish the folder only after every input, hook and queue write succeeds.
    with tempfile.TemporaryDirectory(dir=root, prefix=".pitstop-demo-") as staging:
        folder = Path(staging)
        shutil.copyfile(SAMPLES / "tasks.json", folder / "tasks.json")
        run = queue.new_run(project=str(target), briefing=BRIEFING)
        for task in tasks:
            name = task["metadata"]["file"]
            if name != Path(name).name:
                raise RuntimeError("Invalid sample filename")
            shutil.copyfile(SAMPLES / name, folder / name)
            queue.add(run, task)
        state.write(folder, run)
        install.install(install.settings_path(folder, scope="local"))
        folder.rename(target)
    return target
