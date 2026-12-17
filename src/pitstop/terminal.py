"""Driving the agent's terminal without ever typing into the wrong one.

This module sends two things to a terminal: `/clear`, and one line telling the
agent which task it is on. Both are harmless in the right pane and alarming in
any other, so most of the code here is about proving the pane is the right one
before a single key is sent.

Three proofs, in order:

1. **Ownership.** The pane's process must be an ancestor of this very process,
   and an agent CLI must appear somewhere in that ancestry. A pane id from the
   environment is not enough: it is inherited by anything the agent spawns, so
   a child shell in a different window would happily claim it.
2. **Liveness.** The CLI must still be running, still be the foreground process
   group of its terminal, and still be the same process it was when we started.
   Process ids are reused, so a start marker is recorded at bind time and
   re-checked. Process facts come from `process.py`, which reads `/proc` on
   Linux and `ps` on macOS.
3. **Readiness.** The prompt must be visibly empty and idle. An agent mid-turn,
   a pane scrolled into copy mode, or a prompt with queued text all read as not
   ready, and not ready always means do nothing.

Then the send itself is two-phase. The text is typed literally, the pane is
polled until that exact text is rendered at the prompt, and only then is Enter
sent. If the text never renders, Enter is never sent, so the failure mode is a
line of unsubmitted text a human can see and delete. There is no path here that
submits something half-typed.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass

from .process import ProcessError, ancestry, read

#: Claude Code's prompt glyph. Codex and friends use the same heavy angle.
PROMPT_GLYPH = "\u276f"
#: tmux calls are local and must never hang a hook.
TMUX_TIMEOUT = 2.0
#: How long to wait for typed text to render before giving up without Enter.
RENDER_TIMEOUT = 1.0
POLL_INTERVAL = 0.025
#: Substrings that mean the agent is mid-turn, whatever the cursor row says.
BUSY_MARKERS = ("esc to interrupt", "esc to cancel")
#: Executable names accepted as "an agent CLI". Extend via PITSTOP_AGENT_NAMES.
DEFAULT_AGENT_NAMES = ("claude", "codex", "gemini", "opencode", "crush", "amp")


class TerminalError(RuntimeError):
    """The terminal could not be proven safe to type into."""


@dataclass(frozen=True)
class Owner:
    """The pane that is proven to host this agent session."""

    socket: str
    pane: str
    pane_pid: int
    pane_start: str
    cli_pid: int
    cli_start: str

    def as_dict(self) -> dict[str, object]:
        return {
            "socket": self.socket,
            "pane": self.pane,
            "pane_pid": self.pane_pid,
            "pane_start": self.pane_start,
            "cli_pid": self.cli_pid,
            "cli_start": self.cli_start,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> Owner:
        return cls(
            socket=str(payload["socket"]),
            pane=str(payload["pane"]),
            pane_pid=int(payload["pane_pid"]),
            pane_start=str(payload["pane_start"]),
            cli_pid=int(payload["cli_pid"]),
            cli_start=str(payload["cli_start"]),
        )


def agent_names() -> tuple[str, ...]:
    override = os.environ.get("PITSTOP_AGENT_NAMES", "").strip()
    if not override:
        return DEFAULT_AGENT_NAMES
    return tuple(name.strip() for name in override.split(",") if name.strip())


def start_marker(pid: int) -> str:
    """A string that identifies one incarnation of one pid, whatever reads it."""
    return read(pid).start


def tmux(owner: Owner | str, *args: str) -> str:
    socket = owner if isinstance(owner, str) else owner.socket
    return subprocess.check_output(
        ["tmux", "-S", socket, *args],
        text=True,
        timeout=TMUX_TIMEOUT,
        stderr=subprocess.PIPE,
    )


def discover_owner() -> Owner:
    """Prove the pane in the environment is an ancestor of this process.

    Raises rather than returning None: a caller that cannot establish ownership
    must not fall back to "probably fine", because the fallback types into
    someone's shell.
    """
    socket = os.environ.get("TMUX", "").rsplit(",", 2)[0]
    pane = os.environ.get("TMUX_PANE", "")
    if not socket or not re.fullmatch(r"%\d+", pane):
        raise TerminalError(
            "pitstop drives the agent through its own tmux pane, and this process is not in one. "
            "Start the agent inside tmux, then run `pitstop init` again."
        )
    try:
        pane_pid = int(tmux(socket, "display-message", "-p", "-t", pane, "#{pane_pid}").strip())
    except (subprocess.SubprocessError, ValueError) as error:
        raise TerminalError(f"tmux did not report a pid for pane {pane}: {error}") from error

    names = agent_names()
    try:
        chain = ancestry(os.getpid())
    except ProcessError as error:
        raise TerminalError(f"could not walk the process tree: {error}") from error
    ancestors = {info.pid for info in chain}
    cli_pid = next((info.pid for info in chain if info.comm in names), 0)

    if pane_pid not in ancestors:
        raise TerminalError(
            f"tmux pane {pane} is not an ancestor of this process, so it does not own this session. "
            "This usually means TMUX_PANE was inherited by a process in another pane."
        )
    if not cli_pid:
        raise TerminalError(
            "no agent CLI found in this process's ancestry (looked for: "
            + ", ".join(names)
            + "). Set PITSTOP_AGENT_NAMES if your CLI has a different executable name."
        )
    return Owner(
        socket=socket,
        pane=pane,
        pane_pid=pane_pid,
        pane_start=start_marker(pane_pid),
        cli_pid=cli_pid,
        cli_start=start_marker(cli_pid),
    )


def is_live(owner: Owner) -> bool:
    """True only if the exact CLI we bound to still owns the exact pane we bound to.

    Checks, in one pass: the CLI is not stopped or a zombie; it holds the
    foreground process group of its terminal, which is what tells us input
    reaches it rather than some child; the pane still hosts the same pid; and
    neither process has been replaced by a new one that reused the number.
    """
    try:
        cli = read(owner.cli_pid)
        return bool(
            cli.alive
            and cli.foreground
            and int(tmux(owner, "display-message", "-p", "-t", owner.pane, "#{pane_pid}")) == owner.pane_pid
            and read(owner.pane_pid).start == owner.pane_start
            and cli.start == owner.cli_start
        )
    except (ProcessError, OSError, ValueError, subprocess.SubprocessError):
        return False


def prompt_text(owner: Owner) -> str | None:
    """What is typed at the prompt right now, or None if there is no live prompt.

    None is the honest answer for every ambiguous pane: mid-turn, in copy mode,
    cursor somewhere unexpected. Callers treat None as "do nothing", so an
    unparseable screen can never be mistaken for an empty one.
    """
    try:
        reply = tmux(owner, "display-message", "-p", "-t", owner.pane, "#{cursor_y}|#{pane_in_mode}")
        cursor_raw, mode = reply.strip().split("|")
        pane = tmux(owner, "capture-pane", "-p", "-t", owner.pane)
    except (subprocess.SubprocessError, ValueError):
        return None
    lines = pane.splitlines()
    lowered = pane.lower()
    try:
        cursor = int(cursor_raw)
    except ValueError:
        return None
    if mode != "0" or not 0 <= cursor < len(lines):
        return None
    if any(marker in lowered for marker in BUSY_MARKERS):
        return None
    row = lines[cursor].strip()
    if not row.startswith(PROMPT_GLYPH):
        return None
    return row[1:].lstrip()


#: Why the pane is not ready, in the order the checks run. A caller that only
#: wants a yes or no uses `is_idle`; `doctor` and `status` want the reason,
#: because the one failure mode users cannot debug is a stall with no cause.
READY = "ready"


def readiness(owner: Owner) -> tuple[bool, str]:
    """Whether input can be sent, and if not, which check refused.

    The busy-marker check deliberately scans the whole visible pane rather than
    the cursor row. A real agent TUI redraws, so the marker is only on screen
    while a turn runs; but if some task output leaves that string in the pane,
    this reads busy forever and the run stalls.

    That is the direction to fail in. Over-detecting busy stalls a run, which
    is visible in `pitstop status` and fixed by a keypress. Under-detecting it
    types into a working agent, and a `/clear` landing mid-task is not
    recoverable. So the check stays wide, and the cost of it staying wide is
    paid down by naming the reason everywhere a human looks.
    """
    try:
        reply = tmux(owner, "display-message", "-p", "-t", owner.pane, "#{cursor_y}|#{pane_in_mode}")
        cursor_raw, mode = reply.strip().split("|")
        pane = tmux(owner, "capture-pane", "-p", "-t", owner.pane)
    except (subprocess.SubprocessError, ValueError) as error:
        return False, f"tmux did not answer: {error}"
    if mode != "0":
        return False, "the pane is in copy mode"
    try:
        cursor = int(cursor_raw)
    except ValueError:
        return False, f"tmux reported a non-numeric cursor row ({cursor_raw!r})"
    lines = pane.splitlines()
    if not 0 <= cursor < len(lines):
        return False, f"the cursor is outside the captured pane (row {cursor} of {len(lines)})"
    lowered = pane.lower()
    for marker in BUSY_MARKERS:
        if marker in lowered:
            return False, f"the pane shows {marker!r}, so the agent reads as mid-turn"
    row = lines[cursor].strip()
    if not row.startswith(PROMPT_GLYPH):
        return False, "the cursor is not on a prompt row"
    typed = row[1:].lstrip()
    if typed:
        return False, f"the prompt already holds text ({typed[:40]!r})"
    return True, READY


def is_idle(owner: Owner) -> bool:
    """The agent is at an empty prompt, waiting for a human."""
    return readiness(owner)[0]


def send(owner: Owner, text: str) -> None:
    """Type one line and submit it, or raise having submitted nothing.

    The two phases are the point. `send-keys -l` types the literal text with no
    key interpretation, then the pane is polled until that exact string is
    sitting at the prompt. Enter goes only after that confirmation. A timeout
    leaves visible, unsubmitted text rather than half a command in the agent's
    input.
    """
    if not is_live(owner):
        raise TerminalError("the bound agent session is gone; nothing was sent")
    if not is_idle(owner):
        raise TerminalError("the agent is not at an empty idle prompt; nothing was sent")
    tmux(owner, "send-keys", "-t", owner.pane, "-l", text)
    deadline = time.monotonic() + RENDER_TIMEOUT
    while time.monotonic() < deadline:
        if not is_live(owner):
            raise TerminalError("the agent session changed while text was being typed; Enter was not sent")
        if prompt_text(owner) == text:
            tmux(owner, "send-keys", "-t", owner.pane, "Enter")
            return
        time.sleep(POLL_INTERVAL)
    raise TerminalError(
        "typed text did not render at the prompt within "
        f"{RENDER_TIMEOUT:g}s; Enter was not sent and the line is still editable"
    )
