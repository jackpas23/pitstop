"""The work queue: tasks, the cursor, and what the agent is told to do next.

A task is a unit of work that does not need to remember the one before it.
That is the whole contract, and it is what makes clearing safe: if task 12
needs something task 11 discovered, the queue is wrong, not the driver. Put
the shared thing in the run's `briefing` or on disk, where a cleared context
can read it back.

The continuation sent after a clear is a pointer, never a payload. The agent
is told which task it is on and which command prints the brief. It then reads
the brief itself, from this file, in a fresh context. That is the difference
between this and compaction: compaction carries a summary forward and hopes it
kept the right parts, and this carries nothing forward and re-derives.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

PENDING = "pending"
ACTIVE = "active"
DONE = "done"
DEFERRED = "deferred"
FAILED = "failed"

#: Statuses that still owe work. A run is complete when none remain.
OPEN_STATUSES = frozenset({PENDING, ACTIVE, DEFERRED})
TERMINAL_STATUSES = frozenset({DONE, FAILED})
ALL_STATUSES = OPEN_STATUSES | TERMINAL_STATUSES


class QueueError(ValueError):
    """A queue operation that cannot be satisfied by the run as it stands."""


def new_run(*, briefing: str = "", project: str = "") -> dict[str, Any]:
    """An empty run. Phase and generation belong to the machine, not here."""
    return {
        "run_id": str(uuid.uuid4()),
        "project": project,
        "briefing": briefing,
        "created_at": time.time(),
        "tasks": [],
        "cursor": 0,
        "phase": "idle",
        "generation": str(uuid.uuid4()),
        "session_id": "",
        "laps": 0,
        "history": [],
    }


def new_task(title: str, prompt: str, *, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    if not title.strip():
        raise QueueError("a task needs a title")
    if not prompt.strip():
        raise QueueError(f"task {title!r} needs a prompt; the agent sees this and nothing else")
    return {
        "id": str(uuid.uuid4())[:8],
        "title": title.strip(),
        "prompt": prompt.strip(),
        "status": PENDING,
        "metadata": dict(metadata or {}),
        "started_at": None,
        "finished_at": None,
        "note": "",
        "attempts": 0,
    }


def add(run: dict[str, Any], task: dict[str, Any]) -> dict[str, Any]:
    run["tasks"].append(task)
    return task


def find(run: dict[str, Any], task_id: str) -> dict[str, Any]:
    for task in run["tasks"]:
        if task["id"] == task_id:
            return task
    raise QueueError(f"no task {task_id!r} in this run")


def current(run: dict[str, Any]) -> dict[str, Any] | None:
    """The task the agent is working, or would work next.

    The cursor can point past the end once the last task settles; that is how
    a run reports complete without a special case.
    """
    cursor = run.get("cursor", 0)
    tasks = run["tasks"]
    if not 0 <= cursor < len(tasks):
        return None
    return tasks[cursor]


def remaining(run: dict[str, Any]) -> list[dict[str, Any]]:
    return [task for task in run["tasks"] if task["status"] in OPEN_STATUSES]


def is_complete(run: dict[str, Any]) -> bool:
    return not remaining(run)


def start(run: dict[str, Any]) -> dict[str, Any] | None:
    """Mark the cursor task active. Idempotent, so a replayed hook is harmless."""
    task = current(run)
    if task is None:
        return None
    if task["status"] == PENDING or task["status"] == DEFERRED:
        task["status"] = ACTIVE
        task["started_at"] = time.time()
        task["attempts"] = int(task.get("attempts", 0)) + 1
    return task


def settle(run: dict[str, Any], task_id: str, status: str, note: str = "") -> dict[str, Any]:
    """Record a verdict on one task. Does not move the cursor; `advance` does that.

    Keeping these apart is what lets a task be settled by the agent in one turn
    and the context cleared by the driver in another, with a crash in between
    leaving a state that still reads correctly.
    """
    if status not in ALL_STATUSES:
        raise QueueError(f"{status!r} is not a task status")
    task = find(run, task_id)
    task["status"] = status
    task["note"] = note
    if status in TERMINAL_STATUSES:
        task["finished_at"] = time.time()
    return task


def advance(run: dict[str, Any]) -> dict[str, Any] | None:
    """Move the cursor to the next task that still owes work.

    Walks forward from the cursor and wraps once, so a deferred task earlier in
    the queue is picked up again rather than stranded behind the cursor.
    """
    tasks = run["tasks"]
    count = len(tasks)
    if not count:
        run["cursor"] = 0
        return None
    start_at = run.get("cursor", 0) + 1
    for offset in range(count):
        index = (start_at + offset) % count
        if tasks[index]["status"] in OPEN_STATUSES:
            run["cursor"] = index
            return tasks[index]
    run["cursor"] = count
    return None


def defer(run: dict[str, Any], task_id: str, reason: str) -> dict[str, Any]:
    if not reason.strip():
        raise QueueError("a deferral needs a reason; an unexplained one reads as a silent drop")
    return settle(run, task_id, DEFERRED, reason.strip())


def brief(run: dict[str, Any]) -> str:
    """What the agent reads in a fresh context. The only thing that crosses a clear."""
    task = current(run)
    if task is None:
        return "This run is complete. Every task has settled."
    position = run["cursor"] + 1
    total = len(run["tasks"])
    done = sum(1 for item in run["tasks"] if item["status"] in TERMINAL_STATUSES)
    lines = [
        f"# pitstop task {position} of {total}  ·  {done} settled  ·  {len(remaining(run))} open",
        "",
        f"## {task['title']}",
        f"id: `{task['id']}`" + (f"  ·  attempt {task['attempts']}" if task["attempts"] > 1 else ""),
        "",
        task["prompt"],
    ]
    if task["metadata"]:
        lines += ["", "### Task data", "```json", _pretty(task["metadata"]), "```"]
    if run.get("briefing"):
        lines += ["", "### Standing instructions for every task in this run", run["briefing"]]
    lines += [
        "",
        "### When you finish, record it and then stop",
        "",
        f"    pitstop done {task['id']} --note '<one line on what you did>'",
        "",
        "Blocked instead of finished:",
        "",
        f"    pitstop defer {task['id']} --reason '<what is blocking it>'",
        "",
        "Then END YOUR TURN. Do not fetch another task, do not run `pitstop",
        "brief` again, do not carry on. This context is about to be cleared",
        "and the next task arrives in a fresh one by itself. Working ahead",
        "keeps this context alive and defeats the point of the queue.",
        "",
        "Record nothing and the run stalls here on purpose, because a task",
        "whose outcome was never recorded cannot be told from one never run.",
    ]
    return "\n".join(lines)


#: Shown instead of a task while a clear is owed. Without it there is nothing
#: to stop a capable agent settling a task and pulling the next brief in the
#: same turn, finishing the whole queue in one context while the tool quietly
#: does nothing. Measured on a live Claude Code run: three tasks, zero laps.
HOLD = """# Stop here

Your task is settled and pitstop is about to clear this context.

Do not fetch another task and do not keep working. End your turn now, with one
short line about what you did if you like. The next brief arrives by itself in
a fresh context, which is the entire point of this tool.
"""


def _pretty(payload: dict[str, Any]) -> str:
    import json

    return json.dumps(payload, indent=2, sort_keys=True)


def summary(run: dict[str, Any]) -> dict[str, Any]:
    counts = {status: 0 for status in sorted(ALL_STATUSES)}
    for task in run["tasks"]:
        counts[task["status"]] = counts.get(task["status"], 0) + 1
    return {
        "run_id": run["run_id"],
        "phase": run["phase"],
        "cursor": run["cursor"],
        "total": len(run["tasks"]),
        "laps": run.get("laps", 0),
        "counts": counts,
        "complete": is_complete(run),
    }
