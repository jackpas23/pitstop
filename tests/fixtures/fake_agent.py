#!/usr/bin/env python3
"""A stand-in agent that honours the parts of the harness contract pitstop uses.

pitstop talks to an agent through exactly four things: a prompt glyph at an
idle cursor, a busy marker while a turn runs, a `/clear` that starts a new
session, and hooks carrying a session id. This implements those four and
nothing else, so the end-to-end test drives a real tmux pane, a real hook
subprocess and the real state machine without needing a model or a network.

It is a test fixture, not a shim anyone should ship. Its value is that it fails
the same way a real agent would if pitstop typed at the wrong moment, submitted
a partial line, or cleared a context that had not settled.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

GLYPH = "\u276f"
LOG = Path(os.environ["FAKE_AGENT_LOG"])
HOOK = [sys.executable, "-m", "pitstop.hook"]
BUSY = "working... (esc to interrupt)"
CLEAR_SCREEN = "\033[2J\033[H"
#: Lines of transcript kept on screen. A real agent TUI owns the visible pane
#: and repaints it, so the busy marker is gone the instant a turn ends. An
#: earlier version of this fixture used plain prints, left the marker in the
#: scrollback, and made pitstop read busy forever. That was the fixture being
#: unfaithful, but it is also exactly how a real wedge would look.
HISTORY = 12


def note(event: str, **fields: object) -> None:
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": time.time(), "event": event, **fields}) + "\n")


def fire(event: str, session: str) -> None:
    """Run the hook the way a harness does: JSON on stdin, output ignored."""
    payload = json.dumps({"session_id": session, "hook_event_name": event, "cwd": os.getcwd()})
    result = subprocess.run(HOOK, input=payload, capture_output=True, text=True, timeout=30)
    note("hook", name=event, session=session, code=result.returncode)


def paint(transcript: list[str], *, busy: bool) -> None:
    """Repaint the pane the way a TUI does, so nothing outlives its turn."""
    body = "\n".join(transcript[-HISTORY:])
    status = f"\n{BUSY}" if busy else ""
    sys.stdout.write(f"{CLEAR_SCREEN}{body}{status}\n{GLYPH} ")
    sys.stdout.flush()


def work(line: str, session: str, transcript: list[str]) -> None:
    """One turn: show a busy marker, do the task, settle it, then go idle.

    The busy marker is the important part. pitstop must not type while it is on
    screen, so a turn too fast to observe would hide exactly the bug this test
    exists to catch. It is held for a beat and then repainted away.
    """
    paint(transcript, busy=True)
    fire("UserPromptSubmit", session)
    brief = subprocess.run(["pitstop", "brief", "--json"], capture_output=True, text=True, timeout=30)
    try:
        task = json.loads(brief.stdout)["task"]
    except (json.JSONDecodeError, KeyError, TypeError):
        task = None
    if task:
        note("read_brief", task_id=task["id"], title=task["title"])
        subprocess.run(
            ["pitstop", "done", task["id"], "--note", f"handled {task['title']}"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        note("settled", task_id=task["id"])
        transcript.append(f"  done: {task['title']}")
    else:
        note("no_task")
        transcript.append("  nothing to do")
    time.sleep(0.4)
    fire("Stop", session)
    paint(transcript, busy=False)


def main() -> int:
    session = str(uuid.uuid4())
    transcript: list[str] = []
    note("session_start", session=session)
    fire("SessionStart", session)
    paint(transcript, busy=False)

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            paint(transcript, busy=False)
            continue
        note("input", text=line, session=session)
        if line == "/exit":
            return 0
        if line == "/clear":
            # What a real clear does, as far as pitstop can observe: wipe the
            # pane and start a new session, which the SessionStart hook
            # reports. That new id is the only acknowledgement pitstop gets.
            session = str(uuid.uuid4())
            transcript = []
            note("cleared", session=session)
            fire("SessionStart", session)
            paint(transcript, busy=False)
        else:
            transcript.append(f"{GLYPH} {line}")
            work(line, session, transcript)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
