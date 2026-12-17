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
* When there is work the terminal is not ready for yet, the hook leaves a
  waiter behind and returns. Hooks are edge-triggered and readiness is a
  level: the Stop hook fires while the busy marker is still painted, and the
  idle prompt that arrives a moment later has no event attached to it.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from . import machine, state, waiter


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


def _leave_a_waiter(root: Path) -> None:
    """Spawn one watcher for this generation, and only one.

    The generation is recorded under a separate key so a burst of hooks around
    a single turn cannot start a crowd of them, and so a waiter from a lap
    that has already finished never counts as the current one.
    """
    try:
        with state.transaction(root) as run:
            generation = str(run.get("generation") or "")
            if not generation or run.get("waiter_generation") == generation:
                return
            run["waiter_generation"] = generation
    except state.StateError:
        return
    waiter.spawn(root, generation)


def main(argv: list[str] | None = None) -> int:
    payload = _payload()
    root = project_root(payload)
    if not state.exists(root):
        return 0
    session = str(payload.get("session_id") or "")
    try:
        phase = machine.tick(root, session_id=session, rebind=True)
        if phase in machine.ACTIONABLE:
            _leave_a_waiter(root)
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
