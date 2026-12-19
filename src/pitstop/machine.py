"""The lap: settle a task, clear to zero, resume pointed at the next one.

    running ──task settled──▶ prepared ──/clear──▶ clear_sent
       ▲                                               │
       │                                        new session seen
       └──── continuation sent ◀── resume_pending ◀────┘

Every transition mints a new generation id. Anything that acts on the run
carries the generation it was scheduled for and does nothing if that no longer
matches, which is how a hook that fires late cannot clear a context the agent
has already moved on from. Generations are cheap; a stale `/clear` is not.

Two rules decide everything here:

**Only move on proof.** The cursor advances because a task's outcome was
recorded, never because a turn ended. An agent that stops without settling its
task leaves the run exactly where it was, which is the correct reading: a task
whose outcome was never written down is indistinguishable from one that never
ran, and guessing between those is how work silently disappears.

**An uncertain transition stays on disk.** If the terminal cannot be proven
ready, nothing is sent and the phase does not change. The next hook tries
again. There is no timeout that forces a guess, because the cost of waiting is
a stalled run a human can see, and the cost of guessing is a cleared context
mid-task.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any

from . import queue, state
from .terminal import Owner, TerminalError, discover_owner, is_live, readiness, send

IDLE = "idle"
RUNNING = "running"
PREPARED = "prepared"
CLEAR_SENT = "clear_sent"
RESUME_PENDING = "resume_pending"
COMPLETE = "complete"
ERROR = "error"

#: Phases where the driver owes the terminal an action.
ACTIONABLE = frozenset({PREPARED, RESUME_PENDING})
HANDOFF_PROMPT = "Continue my Pitstop handoff. Ask if the request is missing."
NATIVE_PROMPT = "Continue only unfinished work from the summary. Do not repeat actions."
CLEAR_COMMAND = "/clear"
#: Keep the tail bounded; this is a debugging aid, not an audit log.
HISTORY_LIMIT = 200
#: After this long in one actionable phase, a run is stalled rather than busy,
#: and `pitstop status` says so. A real turn can legitimately run for minutes,
#: so this is generous: it exists to catch a wedge, not to police slow work.
STALL_SECONDS = 600.0


def clear_is_owed(run: dict[str, Any]) -> bool:
    """A clear is coming and the agent must not be handed more work.

    Only true when something can actually deliver it. An unbound run reaches
    the same phases with no driver behind them, and refusing to show a brief
    there would strand anyone clearing by hand.
    """
    return run.get("phase") in {PREPARED, CLEAR_SENT, RESUME_PENDING} and isinstance(run.get("owner"), dict)


def _now() -> float:
    return time.time()


def _mint(run: dict[str, Any]) -> str:
    run["generation"] = str(uuid.uuid4())
    return run["generation"]


def _record(run: dict[str, Any], event: str, detail: str = "") -> None:
    run.setdefault("history", []).append({"at": _now(), "phase": run["phase"], "event": event, "detail": detail})
    del run["history"][:-HISTORY_LIMIT]


def _owner(run: dict[str, Any]) -> Owner | None:
    payload = run.get("owner")
    if not isinstance(payload, dict):
        return None
    try:
        return Owner.from_dict(payload)
    except (KeyError, TypeError, ValueError):
        return None


def bind(run: dict[str, Any]) -> Owner:
    """Attach this run to the pane that owns the calling agent process."""
    owner = discover_owner()
    run["owner"] = owner.as_dict()
    _record(run, "bound", f"pane {owner.pane} pid {owner.cli_pid}")
    return owner


def ensure_bound(run: dict[str, Any]) -> bool:
    """Re-point the run at the pane this process is actually running in.

    `pitstop init` binds to whoever ran it, which is not always the agent. Set
    a queue up from a second terminal and the run names that terminal, so the
    first thing a hook would do is type `/clear` into the wrong window.

    A hook cannot be in the wrong place: it is spawned by the agent, so its
    pane is the agent's pane by construction. That makes the hook the
    authority, and this the one place a stale binding gets corrected.

    Returns whether the binding changed. Never raises: outside tmux there is
    nothing to bind and that is not an error.
    """
    try:
        owner = discover_owner()
    except TerminalError:
        return False
    current = run.get("owner")
    if isinstance(current, dict) and current.get("pane") == owner.pane and current.get("cli_pid") == owner.cli_pid:
        return False
    previous = current.get("pane", "none") if isinstance(current, dict) else "none"
    run["owner"] = owner.as_dict()
    _record(run, "rebound", f"{previous} -> {owner.pane}")
    _clear_waiting(run)
    return True


def settle_current(run: dict[str, Any], status: str, note: str = "") -> dict[str, Any]:
    """Record the cursor task's outcome. The only thing that lets a lap finish."""
    task = queue.current(run)
    if task is None:
        raise queue.QueueError("there is no current task to settle")
    queue.settle(run, task["id"], status, note)
    _record(run, "settled", f"{task['id']} {status}")
    return task


def prepare(run: dict[str, Any]) -> str:
    """Decide what the run owes now that the cursor task has settled.

    Returns the new phase. Complete when nothing is open, prepared when there
    is a next task to clear for, and the phase is left alone if the cursor task
    has not actually settled yet.
    """
    task = queue.current(run)
    if task is not None and task["status"] in queue.OPEN_STATUSES and task["status"] != queue.DEFERRED:
        return run["phase"]
    if queue.is_complete(run):
        run["phase"] = COMPLETE
        _clear_waiting(run)
        _record(run, "complete", f"{len(run['tasks'])} tasks")
        return COMPLETE
    queue.advance(run)
    run["phase"] = PREPARED
    _mint(run)
    _record(run, "prepared", f"next {queue.current(run)['id'] if queue.current(run) else '-'}")
    return PREPARED


def continuation(run: dict[str, Any]) -> str:
    """The line sent after a clear. A pointer to disk, never a summary.

    It is deliberately this short. Everything the next context needs is in the
    run file, and the agent reads it with one command. Anything written here
    instead would be a summary that a future change to the brief silently
    stops matching.
    """
    task = queue.current(run)
    if run.get("native_compaction"):
        return NATIVE_PROMPT
    if "handoff" in run:
        return HANDOFF_PROMPT
    marker = task["id"] if task else "none"
    return f"pitstop: {marker}. Run `pitstop brief` and follow it."


def _try_send(run: dict[str, Any], owner: Owner, text: str) -> bool:
    """Send if the terminal proves ready. Never raises into a hook."""
    try:
        send(owner, text)
    except TerminalError as error:
        run["last_terminal_error"] = str(error)
        return False
    run.pop("last_terminal_error", None)
    _clear_waiting(run)
    return True


def _waiting(run: dict[str, Any], reason: str) -> None:
    """Note why this phase could not act, keeping the first time it happened.

    The timestamp is what separates "the agent is mid-turn" from "this run has
    been wedged since Tuesday", and those look identical in a single sample.
    """
    if run.get("waiting_reason") != reason:
        run["waiting_reason"] = reason
        run["waiting_since"] = _now()


def _clear_waiting(run: dict[str, Any]) -> None:
    run.pop("waiting_reason", None)
    run.pop("waiting_since", None)


def handoff_times(run: dict[str, Any]) -> dict[str, Any]:
    """Measure from ready-to-clear to next prompt sent, using the retained history."""
    from statistics import median

    samples = []
    start = None
    for entry in run.get("history", []):
        event = entry.get("event")
        if event == "prepared":
            start = entry["at"]
        elif event == "reset":
            start = None
        elif event == "resumed" and start is not None:
            if entry["at"] >= start:
                samples.append(entry["at"] - start)
            start = None
    return {
        "samples": len(samples),
        "median_seconds": round(median(samples), 3) if samples else None,
        "last_seconds": round(samples[-1], 3) if samples else None,
    }


def stalled_for(run: dict[str, Any]) -> float:
    """Seconds this run has been unable to act, or 0.0 if it can."""
    since = run.get("waiting_since")
    if run.get("phase") not in ACTIONABLE or not isinstance(since, (int, float)):
        return 0.0
    return max(0.0, _now() - float(since))


def is_stalled(run: dict[str, Any]) -> bool:
    return stalled_for(run) >= STALL_SECONDS


def act(run: dict[str, Any], *, session_id: str = "") -> str:
    """Advance the machine as far as the terminal currently allows.

    This is the single entry point for every hook. It is safe to call at any
    moment, as often as the hooks fire: each phase does its own readiness check
    and a phase with nothing to do returns immediately.
    """
    phase = run.get("phase", IDLE)
    if phase in {IDLE, COMPLETE, ERROR}:
        return phase

    if session_id and run.get("session_id") != session_id:
        previous = run.get("session_id", "")
        run["session_id"] = session_id
        if phase == CLEAR_SENT:
            # A new session id after a clear is the acknowledgement. Nothing
            # else produces one, so this is the only place the lap counter moves.
            run["phase"] = phase = RESUME_PENDING
            run["laps"] = int(run.get("laps", 0)) + 1
            _mint(run)
            _record(run, "cleared", f"{previous[:8] or '-'} -> {session_id[:8]}")

    owner = _owner(run)
    if owner is None:
        _waiting(run, "this run is not bound to a pane; run `pitstop reset`")
        return phase
    if not is_live(owner):
        _waiting(run, "the bound agent session is not live")
        return phase
    ready, reason = readiness(owner)
    if not ready:
        _waiting(run, reason)
        return phase
    _clear_waiting(run)

    if phase == PREPARED:
        if _try_send(run, owner, CLEAR_COMMAND):
            run["phase"] = CLEAR_SENT
            _record(run, "clear_sent")
        return run["phase"]

    if phase == RESUME_PENDING:
        text = continuation(run)
        if _try_send(run, owner, text):
            queue.start(run)
            run["phase"] = RUNNING
            _record(run, "resumed", text)
        return run["phase"]

    return phase


def tick(root: Path, *, session_id: str = "", rebind: bool = False) -> str:
    """One locked read-modify-write of the machine. What the hook calls.

    `rebind` is for callers that are provably inside the agent's own process
    tree, which means the hook and nothing else.
    """
    with state.transaction(root) as run:
        if rebind:
            ensure_bound(run)
        return act(run, session_id=session_id)


def reset(run: dict[str, Any], *, phase: str = RUNNING) -> str:
    """Clear an error and put the run back in a phase a human chose."""
    run["phase"] = phase
    run.pop("last_terminal_error", None)
    _clear_waiting(run)
    _mint(run)
    _record(run, "reset", phase)
    return phase
