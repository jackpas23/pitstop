"""The hook entry point. Fires constantly, must never cost anything or break anything.

Agent harnesses call hooks around every turn and most tool calls. That makes
this the hottest path in the tool and the one place a bug stops being a bug and
starts being "my agent won't start". So:

* Every failure exits 0. A broken pitstop must never block the agent that hosts
  it. The error is written into the run file where `pitstop status` shows it.
* No run file means exit immediately. Most repos never use pitstop and the hook
  is installed globally.
* All the real work is one locked transaction in `machine.tick`, which returns
  straight away in any phase with nothing to do.
* The hook re-binds the run to its own pane. It is spawned by the agent, so its
  pane is the agent's pane; a queue set up from another terminal is corrected
  here rather than typing into that other terminal.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from . import machine, state


def _payload() -> dict[str, Any]:
    """Harness JSON from stdin. A hook with no stdin is still a valid call."""
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        return {}
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def project_root(payload: dict[str, Any]) -> Path:
    """Where the run file lives: the harness's project dir, else the cwd."""
    for key in ("cwd", "project_dir", "workspace"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return Path(value)
    env = os.environ.get("CLAUDE_PROJECT_DIR") or os.environ.get("PITSTOP_PROJECT_DIR")
    return Path(env) if env else Path.cwd()


def main(argv: list[str] | None = None) -> int:
    payload = _payload()
    root = project_root(payload)
    if not state.exists(root):
        return 0
    session = str(payload.get("session_id") or "")
    try:
        machine.tick(root, session_id=session, rebind=True)
    except state.StateError:
        return 0
    except Exception as error:
        try:
            with state.transaction(root) as run:
                run["last_hook_error"] = f"{type(error).__name__}: {error}"
        except Exception:
            pass
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
