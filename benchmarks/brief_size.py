"""Count the UTF-8 bytes of the same six CLI briefs on any installed Pitstop release."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[1] / "examples" / "everyday" / "tasks.json"
INSTRUCTIONS = (
    "Read the file in the task data. Leave it unchanged. Save your answer as a one-line note. Never send messages."
)


def main() -> None:
    env = dict(os.environ)
    for name in ("TMUX", "TMUX_PANE", "PYTHONPATH"):
        env.pop(name, None)
    with tempfile.TemporaryDirectory() as folder:

        def pitstop(*args: str) -> bytes:
            return subprocess.check_output(["pitstop", *args], env=env, cwd=folder, timeout=20)

        print(pitstop("--version").decode().strip())
        pitstop("init", "--briefing", INSTRUCTIONS)
        pitstop("load", str(MANIFEST))
        sizes = []
        for index, task in enumerate(json.loads(MANIFEST.read_text(encoding="utf-8"))):
            brief = pitstop("brief" if index else "start")
            for value in (task["prompt"], task["file"], INSTRUCTIONS):
                if value.encode() not in brief:
                    raise RuntimeError(f"Missing input in brief {index + 1}")
            sizes.append(len(brief))
            pitstop("done", "--note", "Sample result")
        print(f"{len(sizes)} briefs, {sum(sizes):,} UTF-8 bytes in total")


if __name__ == "__main__":
    main()
