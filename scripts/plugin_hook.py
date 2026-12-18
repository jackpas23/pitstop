"""Run the bundled Pitstop hook without an installed Python package."""

import os
import sys
from pathlib import Path

source = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(source))
# The detached waiter starts a new Python process and needs the same bundle.
os.environ["PYTHONPATH"] = str(source)

from pitstop.cli import main  # noqa: E402

if __name__ == "__main__":
    try:
        auto_at = int(os.environ.get("CLAUDE_PLUGIN_OPTION_AUTO_AT", "160000"))
    except ValueError:
        auto_at = 160000
    args = ["hook", "--direct"]
    if auto_at > 0:
        args.extend(["--auto-at", str(auto_at)])
    raise SystemExit(main(args))
