"""A short-lived watcher for the moment the terminal becomes ready.

Hooks are edge-triggered and readiness is a level. An agent finishes its turn,
the Stop hook fires while the busy marker is still painted, the pane reads as
mid-turn, and the lap is correctly deferred. A moment later the agent goes idle
and the condition everyone was waiting for is true, with no event left to
notice it. The run then sits in `prepared` forever next to a perfectly ready
terminal.

So a hook that finds work it cannot do yet leaves one of these behind: a
detached process that polls readiness, acts the instant it arrives, and exits.
It is deliberately small and deliberately short-lived. A supervisor that
outlives its usefulness is a worse problem than the stall it fixes.

Three things keep it from becoming that:

* It carries the generation it was spawned for and exits the moment the run
  moves on without it, so a stale waiter cannot clear a context that has
  already been cleared.
* One waiter per generation, recorded in the run file, so a burst of hooks
  cannot spawn a crowd.
* A deadline. If the terminal has not become usable within it, the waiter
  exits and leaves the stall visible in `pitstop status`, which is the honest
  outcome rather than a process that polls until the machine is rebooted.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from . import machine, state

#: How long to watch for an idle prompt. Generous enough for a long turn to
#: finish, short enough that a forgotten waiter is gone within the hour.
DEADLINE_SECONDS = 900.0
POLL_SECONDS = 0.25


def spawn(root: Path, generation: str) -> bool:
    """Leave a waiter running for this generation, if there is not one already.

    Detached from the hook completely: a hook that waited on this would hold
    up the agent, which is the one thing a hook may never do.
    """
    try:
        subprocess.Popen(
            [sys.executable, "-m", "pitstop.waiter", str(root), generation],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
            cwd=str(root),
        )
    except (OSError, ValueError):
        return False
    return True


def watch(root: Path, generation: str, *, deadline: float = DEADLINE_SECONDS) -> str:
    """Poll until the machine moves, the generation goes stale, or time runs out."""
    limit = time.monotonic() + deadline
    while time.monotonic() < limit:
        try:
            run = state.read(root)
        except state.StateError:
            return "gone"
        if run.get("generation") != generation:
            return "superseded"
        if run.get("phase") not in machine.ACTIONABLE:
            return "settled"
        if run.get("focus"):
            from . import focus

            if not focus.can_continue(root):
                return "settled"
        try:
            phase = machine.tick(root, session_id=run.get("session_id", ""))
        except state.StateError:
            return "gone"
        if phase not in machine.ACTIONABLE:
            return "acted"
        time.sleep(POLL_SECONDS)
    return "timeout"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        return 2
    root, generation = Path(args[0]), args[1]
    os.environ.setdefault("PITSTOP_PROJECT_DIR", str(root))
    watch(root, generation)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
